"""基于 LangChain 流式的任务总结。"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import Tuple

from langchain_openai import ChatOpenAI

from config import Configuration
from llm import build_openai_client, invoke_with_retry, stream_chat_with_reasoning, stream_with_retry
from models import SummaryState, TodoItem
from prompts import SUMMARIZER_SYSTEM_PROMPT, build_summarizer_user_prompt
from services.notes import NotesTool, _extract_note_id
from services.tool_events import ToolEventEmitter
from utils import strip_tool_calls, strip_thinking_tokens


class SummarizationService:
    """处理同步与流式两种任务总结方式。"""

    def __init__(
        self,
        llm: ChatOpenAI,
        config: Configuration,
        notes_tool: NotesTool | None,
        emitter: ToolEventEmitter,
    ) -> None:
        self._llm = llm
        self._config = config
        self._notes_tool = notes_tool
        self._emitter = emitter
        self._client = build_openai_client(config)

    def summarize_task(self, state: SummaryState, task: TodoItem, context: str) -> str:
        """生成任务专属总结（非流式）。"""

        messages = self._build_messages(state, task, context)
        response = invoke_with_retry(self._llm, messages)
        text = self._clean(str(response.content or ""))
        self._update_task_note(task, text)
        return text or "暂无可用信息"

    def stream_task_summary(
        self,
        state: SummaryState,
        task: TodoItem,
        context: str,
        on_thought=None,
    ) -> Tuple[Iterator[str], Callable[[], str]]:
        """流式输出总结，同时隐藏思考块与工具调用标记。"""

        messages = self._build_messages(state, task, context)
        remove_thinking = self._config.strip_thinking_tokens
        raw_buffer = ""
        visible_output = ""
        emit_index = 0

        def flush_visible() -> Iterator[str]:
            """输出 <think> 块之外的文本。"""

            nonlocal emit_index, raw_buffer
            while True:
                start = raw_buffer.find("<think>", emit_index)
                if start == -1:
                    if emit_index < len(raw_buffer):
                        segment = raw_buffer[emit_index:]
                        emit_index = len(raw_buffer)
                        if segment:
                            yield segment
                    break

                if start > emit_index:
                    segment = raw_buffer[emit_index:start]
                    emit_index = start
                    if segment:
                        yield segment

                end = raw_buffer.find("</think>", start)
                if end == -1:
                    break
                emit_index = end + len("</think>")

        def generator() -> Iterator[str]:
            nonlocal raw_buffer, visible_output, emit_index

            def feed(piece: str) -> Iterator[str]:
                """追加一个数据块，并产出用户可见的片段。"""

                nonlocal raw_buffer, visible_output, emit_index
                raw_buffer += piece
                if remove_thinking:
                    for segment in flush_visible():
                        visible_output += segment
                        if segment:
                            yield segment
                else:
                    visible_output += piece
                    if piece:
                        yield piece

            try:
                if on_thought is not None:
                    for piece, reasoning in stream_chat_with_reasoning(
                        self._client,
                        self._config.resolved_model(),
                        messages,
                    ):
                        if reasoning:
                            on_thought(reasoning)
                        yield from feed(piece)
                else:
                    for chunk in stream_with_retry(self._llm, messages):
                        piece = chunk.content if isinstance(chunk.content, str) else ""
                        yield from feed(piece)
            finally:
                if remove_thinking:
                    for segment in flush_visible():
                        visible_output += segment
                        if segment:
                            yield segment
                self._update_task_note(task, strip_tool_calls(visible_output).strip())

        def get_summary() -> str:
            cleaned = visible_output
            if remove_thinking:
                cleaned = strip_thinking_tokens(cleaned)
            return strip_tool_calls(cleaned).strip()

        return generator(), get_summary

    # ------------------------------------------------------------------
    # 辅助方法
    # ------------------------------------------------------------------
    def _build_messages(self, state: SummaryState, task: TodoItem, context: str) -> list[dict[str, str]]:
        note_guidance = self._sync_task_note(task)
        user_prompt = build_summarizer_user_prompt(
            topic=state.research_topic or "",
            task_title=task.title,
            intent=task.intent,
            query=task.query,
            context=context,
            note_guidance=note_guidance,
        )
        return [
            {"role": "system", "content": SUMMARIZER_SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ]

    def _sync_task_note(self, task: TodoItem) -> str:
        """总结前读取或创建任务笔记。"""

        if self._notes_tool is None:
            return "（笔记功能未启用）"

        if task.note_id:
            parameters = {"action": "read", "note_id": task.note_id}
            result = self._notes_tool.run(parameters)
            self._emitter.emit(
                agent="任务总结专家",
                tool="note",
                parameters=parameters,
                result=result,
                task_id=task.id,
                note_id=task.note_id,
                note_path=task.note_path,
            )
            return f"当前任务笔记 ID：{task.note_id}。请基于上下文与已有笔记整合输出。"

        parameters = {
            "action": "create",
            "task_id": task.id,
            "title": f"任务 {task.id}: {task.title}",
            "note_type": "task_state",
            "tags": ["deep_research", f"task_{task.id}"],
            "content": f"任务目标：{task.intent}\n检索查询：{task.query}",
        }
        result = self._notes_tool.run(parameters)
        note_id = _extract_note_id(result)
        if note_id:
            task.note_id = note_id
            task.note_path = str(self._notes_tool.note_path_for(self._notes_tool.workspace, note_id))
        self._emitter.emit(
            agent="任务总结专家",
            tool="note",
            parameters=parameters,
            result=result,
            task_id=task.id,
            note_id=note_id,
            note_path=task.note_path,
        )
        return f"已创建任务笔记，ID：{note_id}。完成分析后请基于上下文输出总结。"

    def _update_task_note(self, task: TodoItem, summary: str) -> None:
        """将生成的总结写回任务笔记。"""

        if self._notes_tool is None or not task.note_id:
            return

        parameters = {
            "action": "update",
            "note_id": task.note_id,
            "task_id": task.id,
            "title": f"任务 {task.id}: {task.title}",
            "note_type": "task_state",
            "tags": ["deep_research", f"task_{task.id}"],
            "content": summary or "暂无可用信息",
        }
        result = self._notes_tool.run(parameters)
        self._emitter.emit(
            agent="任务总结专家",
            tool="note",
            parameters=parameters,
            result=result,
            task_id=task.id,
            note_id=task.note_id,
            note_path=task.note_path,
        )

    @staticmethod
    def _clean(text: str) -> str:
        return strip_tool_calls(strip_thinking_tokens(text)).strip()
