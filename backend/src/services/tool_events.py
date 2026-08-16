"""供前端 SSE 流使用的工具事件追踪。"""

from __future__ import annotations

from typing import Any, Callable, Optional


class ToolEventEmitter:
    """收集工具调用事件，并将其转换为 SSE 事件负载。"""

    def __init__(self) -> None:
        self._events: list[dict[str, Any]] = []
        self._cursor = 0
        self._sink: Optional[Callable[[dict[str, Any]], None]] = None

    def emit(
        self,
        *,
        agent: str,
        tool: str,
        parameters: dict[str, Any],
        result: str,
        task_id: Optional[int] = None,
        note_id: Optional[str] = None,
        note_path: Optional[str] = None,
    ) -> dict[str, Any]:
        """记录一次工具调用并返回其事件负载。"""

        payload: dict[str, Any] = {
            "type": "tool_call",
            "event_id": len(self._events) + 1,
            "agent": agent,
            "tool": tool,
            "parameters": parameters,
            "result": result,
            "task_id": task_id,
            "note_id": note_id,
        }
        if note_path:
            payload["note_path"] = str(note_path)

        self._events.append(payload)
        if self._sink is not None:
            self._sink(payload)
        return payload

    def set_sink(self, sink: Optional[Callable[[dict[str, Any]], None]]) -> None:
        """注册即时通知回调。"""

        self._sink = sink

    def drain(self, *, step: Optional[int] = None) -> list[dict[str, Any]]:
        """返回尚未消费的事件，可选地为每个事件标注步骤号。"""

        new_events = self._events[self._cursor :]
        self._cursor = len(self._events)
        if step is None:
            return list(new_events)
        return [{**event, "step": step} for event in new_events]

    def reset(self) -> None:
        """清空已记录的事件。"""

        self._events.clear()
        self._cursor = 0
