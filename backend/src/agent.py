"""基于 LangChain 的深度研究工作流编排器。"""

from __future__ import annotations

import logging
from typing import Any, Iterator

from config import Configuration
from llm import build_llm
from models import SummaryState, SummaryStateOutput, TodoItem
from services.notes import NotesTool
from services.planner import PlanningService
from services.reporter import ReportingService
from services.search import SearchService, prepare_research_context
from services.summarizer import SummarizationService
from services.tool_events import ToolEventEmitter

logger = logging.getLogger(__name__)


class DeepResearchAgent:
    """使用 LangChain 组件协调研究流程。"""

    def __init__(self, config: Configuration | None = None) -> None:
        self.config = config or Configuration.from_env()
        self.llm = build_llm(self.config)

        self.notes_tool = (
            NotesTool(self.config.notes_workspace)
            if self.config.enable_notes
            else None
        )
        self.emitter = ToolEventEmitter()

        self.planner = PlanningService(self.llm, self.config, self.notes_tool, self.emitter)
        self.summarizer = SummarizationService(self.llm, self.config, self.notes_tool, self.emitter)
        self.reporting = ReportingService(self.llm, self.config, self.notes_tool, self.emitter)
        self.search_service = SearchService(self.config)

    # ------------------------------------------------------------------
    # 公共接口
    # ------------------------------------------------------------------
    def run(self, topic: str) -> SummaryStateOutput:
        """同步执行研究流程。"""

        state = SummaryState(research_topic=topic)
        state.todo_items = self.planner.plan_todo_list(topic)
        if not state.todo_items:
            state.todo_items = [self.planner.create_fallback_task(topic)]

        for task in state.todo_items:
            try:
                self._execute_task(state, task)
            except Exception as exc:  # 防御性兜底
                logger.exception("任务 %s 执行失败", task.id, exc_info=exc)
                task.status = "failed"

        report, _ = self.reporting.generate_report(state)
        return SummaryStateOutput(
            running_summary=report,
            report_markdown=report,
            todo_items=state.todo_items,
        )

    def run_stream(self, topic: str) -> Iterator[dict[str, Any]]:
        """执行工作流，逐步产出进度事件。"""

        state = SummaryState(research_topic=topic)
        yield {"type": "status", "message": "初始化研究流程"}
        thought_queue: list[dict[str, Any]] = []

        def emit_thoughts(step_override: int | None = None) -> Iterator[dict[str, Any]]:
            while thought_queue:
                thought = thought_queue.pop(0)
                if step_override is not None:
                    thought = {**thought, "step": step_override}
                yield thought

        try:
            yield self._step(
                "正在规划研究任务...",
                kind="thinking_start",
                phase="plan",
                step=0,
            )
            state.todo_items = self.planner.plan_todo_list(
                topic,
                on_thought=lambda rc: thought_queue.append(
                    {"type": "agent_thought", "content": rc, "phase": "plan", "step": 0}
                ),
            )
            for event in emit_thoughts():
                yield event
            yield self._step(
                f"任务规划完成，共 {len(state.todo_items)} 个任务",
                step=0,
            )
            for event in self.emitter.drain(step=0):
                yield event

            if not state.todo_items:
                state.todo_items = [self.planner.create_fallback_task(topic)]

            for index, task in enumerate(state.todo_items, start=1):
                task.stream_token = f"task_{task.id}"

            yield {
                "type": "todo_list",
                "tasks": [self._serialize_task(task) for task in state.todo_items],
                "step": 0,
            }

            for index, task in enumerate(state.todo_items, start=1):
                step = index
                yield self._step(
                    f"开始执行任务 {task.id}：{task.title}",
                    kind="thinking_start",
                    phase="task",
                    task_id=task.id,
                    step=step,
                    title=task.title,
                )
                yield self._task_event(task, "in_progress", step)

                try:
                    yield self._step(
                        f"正在检索：{task.query}",
                        task_id=task.id,
                        step=step,
                    )
                    search_result, notices, answer_text, backend = self.search_service.search(
                        task.query,
                        state.research_loop_count,
                    )
                    task.notices = notices
                    for notice in notices:
                        if notice:
                            yield {
                                "type": "status",
                                "message": notice,
                                "task_id": task.id,
                                "step": step,
                                "stream_token": task.stream_token,
                            }

                    if not search_result or not search_result.get("results"):
                        task.status = "skipped"
                        yield self._task_event(task, "skipped", step)
                        continue

                    results_count = len(search_result.get("results") or [])
                    yield self._step(
                        f"检索完成，获取 {results_count} 条来源",
                        task_id=task.id,
                        step=step,
                    )

                    sources_summary, context = prepare_research_context(
                        search_result,
                        answer_text,
                        self.config,
                    )
                    task.sources_summary = sources_summary
                    state.web_research_results.append(context)
                    state.sources_gathered.append(sources_summary)
                    state.research_loop_count += 1

                    yield {
                        "type": "sources",
                        "task_id": task.id,
                        "latest_sources": sources_summary,
                        "raw_context": context,
                        "backend": backend,
                        "step": step,
                        "stream_token": task.stream_token,
                        "note_id": task.note_id,
                        "note_path": task.note_path,
                    }

                    yield self._step(
                        f"正在总结任务 {task.id}...",
                        task_id=task.id,
                        step=step,
                    )
                    summary_stream, summary_getter = self.summarizer.stream_task_summary(
                        state,
                        task,
                        context,
                        on_thought=lambda rc, tid=task.id, st=step: thought_queue.append(
                            {
                                "type": "agent_thought",
                                "content": rc,
                                "phase": "task",
                                "task_id": tid,
                                "step": st,
                            }
                        ),
                    )
                    for chunk in summary_stream:
                        for event in emit_thoughts():
                            yield event
                        if chunk:
                            yield {
                                "type": "task_summary_chunk",
                                "task_id": task.id,
                                "content": chunk,
                                "step": step,
                                "stream_token": task.stream_token,
                                "note_id": task.note_id,
                                "note_path": task.note_path,
                            }

                    for event in emit_thoughts():
                        yield event
                    for event in self.emitter.drain(step=step):
                        yield event

                    task.summary = summary_getter().strip() or "暂无可用信息"
                    task.status = "completed"
                    yield self._task_event(
                        task,
                        "completed",
                        step,
                        summary=task.summary,
                        sources_summary=task.sources_summary,
                    )
                    yield self._step(
                        f"任务 {task.id} 完成",
                        task_id=task.id,
                        step=step,
                    )
                except Exception as exc:  # defensive guardrail
                    logger.exception("任务 %s 执行失败", task.id, exc_info=exc)
                    task.status = "failed"
                    yield self._task_event(task, "failed", step, detail=str(exc))

            final_step = len(state.todo_items) + 1
            yield self._step(
                "正在生成最终报告...",
                kind="thinking_start",
                phase="report",
                step=final_step,
            )
            report, note_event = self.reporting.generate_report(
                state,
                on_thought=lambda rc, st=final_step: thought_queue.append(
                    {"type": "agent_thought", "content": rc, "phase": "report", "step": st}
                ),
            )
            for event in emit_thoughts():
                yield event
            yield self._step(
                f"最终报告已生成（{len(report)} 字）",
                step=final_step,
            )
            for event in self.emitter.drain(step=final_step):
                yield event
            if note_event:
                yield note_event

            yield {
                "type": "final_report",
                "report": report,
                "note_id": state.report_note_id,
                "note_path": state.report_note_path,
            }
            yield {"type": "done"}
        except Exception as exc:  # 防御性兜底
            logger.exception("流式研究失败", exc_info=exc)
            yield {"type": "error", "detail": str(exc)}

    # ------------------------------------------------------------------
    # 辅助方法
    # ------------------------------------------------------------------
    def _execute_task(self, state: SummaryState, task: TodoItem) -> None:
        """执行单个任务的检索与总结（同步模式）。"""

        search_result, notices, answer_text, _backend = self.search_service.search(
            task.query,
            state.research_loop_count,
        )
        task.notices = notices

        if not search_result or not search_result.get("results"):
            task.status = "skipped"
            return

        sources_summary, context = prepare_research_context(
            search_result,
            answer_text,
            self.config,
        )
        task.sources_summary = sources_summary
        state.web_research_results.append(context)
        state.sources_gathered.append(sources_summary)
        state.research_loop_count += 1

        task.summary = self.summarizer.summarize_task(state, task, context).strip() or "暂无可用信息"
        task.status = "completed"

    def _task_event(self, task: TodoItem, status: str, step: int, **extra: Any) -> dict[str, Any]:
        """构建 task_status 类型的 SSE 事件负载。"""

        payload: dict[str, Any] = {
            "type": "task_status",
            "task_id": task.id,
            "status": status,
            "title": task.title,
            "intent": task.intent,
            "note_id": task.note_id,
            "note_path": task.note_path,
            "step": step,
            "stream_token": task.stream_token,
        }
        payload.update(extra)
        return payload

    @staticmethod
    def _step(
        message: str,
        *,
        kind: str | None = None,
        phase: str | None = None,
        task_id: int | None = None,
        step: int | None = None,
        title: str | None = None,
    ) -> dict[str, Any]:
        """构建描述执行步骤的 agent_step SSE 事件负载。"""

        payload: dict[str, Any] = {"type": "agent_step", "message": message}
        if kind:
            payload["kind"] = kind
        if phase:
            payload["phase"] = phase
        if task_id is not None:
            payload["task_id"] = task_id
        if step is not None:
            payload["step"] = step
        if title:
            payload["title"] = title
        return payload

    @staticmethod
    def _serialize_task(task: TodoItem) -> dict[str, Any]:
        """将任务转换为前端 todo_list 事件所需的格式。"""

        return {
            "id": task.id,
            "title": task.title,
            "intent": task.intent,
            "query": task.query,
            "status": task.status,
            "summary": task.summary,
            "sources_summary": task.sources_summary,
            "note_id": task.note_id,
            "note_path": task.note_path,
            "stream_token": task.stream_token,
        }
