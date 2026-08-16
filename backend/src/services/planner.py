"""基于 LangChain JSON 链的研究任务规划。"""

from __future__ import annotations

import logging
from typing import Any

from langchain_core.messages import AIMessage
from langchain_openai import ChatOpenAI

from config import Configuration
from llm import build_openai_client, invoke_with_retry, stream_chat_with_reasoning
from models import TodoItem
from prompts import PLANNER_SYSTEM_PROMPT, PLANNER_USER_TEMPLATE, get_current_date
from services.notes import NotesTool, _extract_note_id
from services.tool_events import ToolEventEmitter
from utils import extract_json_payload, truncate

logger = logging.getLogger(__name__)


class PlanningService:
    """将研究主题拆解为可执行的任务。"""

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

    def plan_todo_list(self, topic: str, on_thought=None) -> list[TodoItem]:
        """让模型将主题拆解为结构化任务。"""

        user_prompt = PLANNER_USER_TEMPLATE.format(
            current_date=get_current_date(),
            research_topic=topic,
        )
        messages = [
            {"role": "system", "content": PLANNER_SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ]

        if on_thought is not None:
            try:
                text = self._stream_json(messages, on_thought)
            except Exception as exc:
                logger.warning("规划流式调用失败（%s），回退到普通调用", exc)
                text = self._invoke_json(messages)
        else:
            text = self._invoke_json(messages)
        logger.info("规划器原始输出（已截断）：%s", truncate(text))

        todo_items: list[TodoItem] = []
        payload = extract_json_payload(text)
        tasks: list[Any] = []

        if isinstance(payload, dict):
            candidate = payload.get("tasks")
            if isinstance(candidate, list):
                tasks = candidate
        elif isinstance(payload, list):
            tasks = payload

        for idx, item in enumerate(tasks, start=1):
            if not isinstance(item, dict):
                continue
            title = str(item.get("title") or f"任务{idx}").strip()
            intent = str(item.get("intent") or "聚焦主题的关键问题").strip()
            query = str(item.get("query") or topic).strip() or topic
            todo_items.append(
                TodoItem(
                    id=idx,
                    title=title,
                    intent=intent,
                    query=query,
                )
            )

        for task in todo_items:
            self._create_task_note(task)

        logger.info("规划器生成 %d 个任务", len(todo_items))
        return todo_items

    @staticmethod
    def create_fallback_task(topic: str) -> TodoItem:
        """规划失败时创建一个最小化的兜底任务。"""

        return TodoItem(
            id=1,
            title="基础背景梳理",
            intent="收集主题的核心背景与最新动态",
            query=f"{topic} 最新进展" if topic else "基础背景梳理",
        )

    # ------------------------------------------------------------------
    # 辅助方法
    # ------------------------------------------------------------------
    def _invoke_json(self, messages: list[dict[str, str]]) -> str:
        """调用模型要求输出严格 JSON，失败时容错回退。"""

        try:
            bound = self._llm.bind(response_format={"type": "json_object"})
            response = invoke_with_retry(bound, messages)
            if isinstance(response, AIMessage):
                return str(response.content or "")
            return str(response)
        except Exception as exc:  # 回退：普通生成 + 容错解析
            logger.warning("JSON 模式不可用（%s），回退到普通输出", exc)
            response = invoke_with_retry(self._llm, messages)
            if isinstance(response, AIMessage):
                return str(response.content or "")
            return str(response)

    def _stream_json(self, messages: list[dict[str, str]], on_thought) -> str:
        """流式执行规划调用，同时捕获模型的推理内容。"""

        parts: list[str] = []
        for content, reasoning in stream_chat_with_reasoning(
            self._client,
            self._config.resolved_model(),
            messages,
            response_format={"type": "json_object"},
        ):
            if reasoning:
                on_thought(reasoning)
            if content:
                parts.append(content)
        return "".join(parts)

    def _create_task_note(self, task: TodoItem) -> None:
        """为任务创建笔记，并发出工具调用事件。"""

        if self._notes_tool is None:
            return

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
            agent="研究规划专家",
            tool="note",
            parameters=parameters,
            result=result,
            task_id=task.id,
            note_id=note_id,
            note_path=task.note_path,
        )
