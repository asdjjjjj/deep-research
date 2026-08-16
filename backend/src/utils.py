"""通用工具函数。"""

from __future__ import annotations

import json
import re
from typing import Any


def strip_thinking_tokens(text: str) -> str:
    """移除模型输出中的 <think>...</think> 思考片段。"""

    while "<think>" in text and "</think>" in text:
        start = text.find("<think>")
        end = text.find("</think>") + len("</think>")
        text = text[:start] + text[end:]
    return text


TOOL_CALL_PATTERN = re.compile(r"\[TOOL_CALL:[^\]]+\]", re.IGNORECASE)


def strip_tool_calls(text: str) -> str:
    """移除文本中的 [TOOL_CALL:...] 工具调用标记。"""

    return TOOL_CALL_PATTERN.sub("", text)


def extract_json_payload(text: str) -> Any:
    """尽力从模型输出中提取 JSON 对象或数组。"""

    text = text.strip()

    for start_ch, end_ch in (("{", "}"), ("[", "]")):
        start = text.find(start_ch)
        end = text.rfind(end_ch)
        if start != -1 and end > start:
            candidate = text[start : end + 1]
            try:
                return json.loads(candidate)
            except json.JSONDecodeError:
                continue

    return None


def truncate(text: str, limit: int = 200) -> str:
    """截断文本，用于日志输出。"""

    text = text.replace("\n", " ")
    return text if len(text) <= limit else text[:limit] + "..."
