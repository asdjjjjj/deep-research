"""最终报告生成。"""

from __future__ import annotations

import logging
from typing import Any

from langchain_openai import ChatOpenAI

from config import Configuration
from llm import build_openai_client, invoke_with_retry, stream_chat_with_reasoning
from models import SummaryState, TodoItem
from prompts import REPORTER_SYSTEM_PROMPT, build_reporter_user_prompt
from services.notes import NotesTool, _extract_note_id
from services.tool_events import ToolEventEmitter
from utils import strip_tool_calls, strip_thinking_tokens

logger = logging.getLogger(__name__)


class ReportingService:
    """将各任务结果汇总为最终结构化报告。"""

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

    def generate_report(self, state: SummaryState, on_thought=None) -> tuple[str, dict[str, Any] | None]:
        """生成报告，并（可选）返回 report_note 事件负载。"""

        tasks_block: list[str] = []
        for task in state.todo_items:
            note_content = self._read_task_note(task)
            summary_block = task.summary or "暂无可用信息"
            sources_block = task.sources_summary or "暂无来源"
            tasks_block.append(
                f"### 任务 {task.id}: {task.title}\n"
                f"- 任务目标：{task.intent}\n"
                f"- 检索查询：{task.query}\n"
                f"- 执行状态：{task.status}\n"
                f"- 任务总结：\n{summary_block}\n"
                f"- 来源概览：\n{sources_block}\n"
            )
            if note_content:
                tasks_block.append(f"- 任务笔记：\n{note_content}\n")

        note_references = []
        for task in state.todo_items:
            if task.note_id:
                note_references.append(f"- 任务 {task.id}《{task.title}》：note_id={task.note_id}")
        notes_section = "\n".join(note_references) if note_references else "- 暂无可用任务笔记"

        user_prompt = build_reporter_user_prompt(
            topic=state.research_topic or "",
            tasks_block="".join(tasks_block),
            notes_section=notes_section,
        )
        messages = [
            {"role": "system", "content": REPORTER_SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ]

        if on_thought is not None:
            try:
                parts: list[str] = []
                for content, reasoning in stream_chat_with_reasoning(
                    self._client,
                    self._config.resolved_model(),
                    messages,
                ):
                    if reasoning:
                        on_thought(reasoning)
                    if content:
                        parts.append(content)
                report = strip_tool_calls(strip_thinking_tokens("".join(parts))).strip()
            except Exception as exc:
                logger.warning("报告流式调用失败（%s），回退到普通调用", exc)
                response = invoke_with_retry(self._llm, messages)
                report = strip_tool_calls(strip_thinking_tokens(str(response.content or ""))).strip()
        else:
            response = invoke_with_retry(self._llm, messages)
            report = strip_tool_calls(strip_thinking_tokens(str(response.content or ""))).strip()
        if not report:
            report = "报告生成失败，请检查输入。"

        state.structured_report = report
        state.running_summary = report

        note_event = self._create_conclusion_note(state, report)
        logger.info("报告已生成（%d 字）", len(report))
        return report, note_event

    # ------------------------------------------------------------------
    # 辅助方法
    # ------------------------------------------------------------------
    def _read_task_note(self, task: TodoItem) -> str:
        """读取任务笔记并发出工具调用事件。"""

        if self._notes_tool is None or not task.note_id:
            return ""

        parameters = {"action": "read", "note_id": task.note_id}
        result = self._notes_tool.run(parameters)
        self._emitter.emit(
            agent="报告撰写专家",
            tool="note",
            parameters=parameters,
            result=result,
            task_id=task.id,
            note_id=task.note_id,
            note_path=task.note_path,
        )
        return result

    def _create_conclusion_note(self, state: SummaryState, report: str) -> dict[str, Any] | None:
        """将最终报告持久化为结论笔记。"""

        if self._notes_tool is None:
            return None

        parameters = {
            "action": "create",
            "title": f"研究报告：{state.research_topic}",
            "note_type": "conclusion",
            "tags": ["deep_research", "report"],
            "content": report[:4000],
        }
        result = self._notes_tool.run(parameters)
        note_id = _extract_note_id(result)
        if not note_id:
            return None

        state.report_note_id = note_id
        state.report_note_path = str(self._notes_tool.note_path_for(self._notes_tool.workspace, note_id))

        self._emitter.emit(
            agent="报告撰写专家",
            tool="note",
            parameters=parameters,
            result=result,
            note_id=note_id,
            note_path=state.report_note_path,
        )

        return {
            "type": "report_note",
            "note_id": note_id,
            "title": parameters["title"],
            "note_path": state.report_note_path,
        }
