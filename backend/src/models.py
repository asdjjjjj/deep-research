"""深度研究工作流使用的状态模型。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional


@dataclass(kw_only=True)
class TodoItem:
    """单个研究任务。"""

    id: int
    title: str
    intent: str
    query: str
    status: str = field(default="pending")
    summary: Optional[str] = field(default=None)
    sources_summary: Optional[str] = field(default=None)
    notices: list[str] = field(default_factory=list)
    note_id: Optional[str] = field(default=None)
    note_path: Optional[str] = field(default=None)
    stream_token: Optional[str] = field(default=None)


@dataclass(kw_only=True)
class SummaryState:
    """研究工作流共享的可变状态。"""

    research_topic: Optional[str] = field(default=None)
    web_research_results: list = field(default_factory=list)
    sources_gathered: list = field(default_factory=list)
    research_loop_count: int = field(default=0)
    running_summary: Optional[str] = field(default=None)
    todo_items: list = field(default_factory=list)
    structured_report: Optional[str] = field(default=None)
    report_note_id: Optional[str] = field(default=None)
    report_note_path: Optional[str] = field(default=None)


@dataclass(kw_only=True)
class SummaryStateOutput:
    """返回给调用方的最终结果。"""

    running_summary: Optional[str] = field(default=None)
    report_markdown: Optional[str] = field(default=None)
    todo_items: List[TodoItem] = field(default_factory=list)
