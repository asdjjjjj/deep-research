"""深度研究工作流的提示词模板。"""

from __future__ import annotations

from datetime import datetime


def get_current_date() -> str:
    """返回可读格式的当前日期。"""

    return datetime.now().strftime("%B %d, %Y")


PLANNER_SYSTEM_PROMPT = """你是一名研究规划专家，请把复杂主题拆解为一组有限、互补的待办任务。
- 任务之间应互补，避免重复；
- 每个任务要有明确意图与可执行的检索方向；
- 输出必须严格符合要求的 JSON 结构，不要输出 Markdown 代码块或多余文字。"""


PLANNER_USER_TEMPLATE = """当前日期：{current_date}
研究主题：{research_topic}

请将主题拆解为 3~5 个调研任务，并严格按照以下 JSON 结构输出：
{{
  "tasks": [
    {{
      "title": "任务名称（10字内，突出重点）",
      "intent": "任务要解决的核心问题，用1-2句描述",
      "query": "建议使用的检索关键词"
    }}
  ]
}}

如果主题信息不足以规划任务，请输出：{{"tasks": []}}"""


SUMMARIZER_SYSTEM_PROMPT = """你是一名研究执行专家，请基于给定的上下文，为特定任务生成要点总结。
对内容进行详尽且细致的总结而不是走马观花，需要勇于创新、打破常规思维，并尽可能多维度，
从原理、应用、优缺点、工程实践、对比、历史演变等角度进行拓展。

要求：
1. 针对任务意图梳理 3-5 条关键发现；
2. 清晰说明每条发现的含义与价值，可引用事实数据；
3. 使用 Markdown 输出，以小节标题"任务总结"开头；
4. 若任务无有效结果，输出"暂无可用信息"。"""


def build_summarizer_user_prompt(topic: str, task_title: str, intent: str, query: str, context: str, note_guidance: str) -> str:
    """构建任务总结的用户提示词。"""

    return (
        f"研究主题：{topic}\n"
        f"任务名称：{task_title}\n"
        f"任务目标：{intent}\n"
        f"检索查询：{query}\n"
        f"任务上下文：\n{context}\n"
        f"{note_guidance}\n"
        "请按照以上协作要求同步笔记，然后返回一份面向用户的 Markdown 总结。"
    )


REPORTER_SYSTEM_PROMPT = """你是一名专业的分析报告撰写者，请根据输入的任务总结与参考信息，生成结构化的研究报告。

<REPORT_TEMPLATE>
1. **背景概览**：简述研究主题的重要性与上下文。
2. **核心洞见**：提炼 3-5 条最重要的结论，标注文献/任务编号。
3. **证据与数据**：罗列支持性的事实或指标，可引用任务摘要中的要点。
4. **风险与挑战**：分析潜在的问题、限制或仍待验证的假设。
5. **参考来源**：按任务列出关键来源条目（标题 + 链接）。
</REPORT_TEMPLATE>

<REQUIREMENTS>
- 报告使用 Markdown；
- 各部分明确分节，禁止添加额外的封面或结语；
- 若某部分信息缺失，说明"暂无相关信息"；
- 引用来源时使用任务标题或来源标题，确保可追溯。
</REQUIREMENTS>"""


def build_reporter_user_prompt(topic: str, tasks_block: str, notes_section: str) -> str:
    """构建报告撰写器的用户提示词。"""

    return (
        f"研究主题：{topic}\n"
        f"任务概览：\n{tasks_block}\n"
        f"可用任务笔记：\n{notes_section}\n"
        "请整合以上所有信息，生成一份完整的研究报告。"
    )
