"""LangChain 大模型工厂。"""

from __future__ import annotations

import time
from collections.abc import Iterator
from typing import Any, Optional

from langchain_openai import ChatOpenAI
from openai import OpenAI

from config import Configuration


def build_llm(config: Configuration) -> ChatOpenAI:
    """构建指向 OpenAI 兼容端点的 ChatOpenAI 客户端。"""

    return ChatOpenAI(
        model=config.resolved_model(),
        api_key=config.llm_api_key,
        base_url=config.llm_base_url,
        temperature=0.0,
        timeout=config.llm_timeout,
        streaming=True,
    )


def build_openai_client(config: Configuration) -> OpenAI:
    """构建底层 OpenAI 客户端（用于捕获 reasoning_content 推理内容）。"""

    return OpenAI(
        api_key=config.llm_api_key,
        base_url=config.llm_base_url,
        timeout=config.llm_timeout,
    )


def invoke_with_retry(llm: ChatOpenAI, messages: list[dict[str, Any]], attempts: int = 2) -> Any:
    """调用大模型，遇到瞬时网络错误时重试一次。"""

    for attempt in range(attempts):
        try:
            return llm.invoke(messages)
        except Exception:
            if attempt == attempts - 1:
                raise
            time.sleep(1.0)


def stream_with_retry(llm: ChatOpenAI, messages: list[dict[str, Any]], attempts: int = 2) -> Iterator[Any]:
    """流式调用大模型，若请求本身失败则重试一次。"""

    for attempt in range(attempts):
        try:
            stream = llm.stream(messages)
            first = next(stream)
            yield first
            yield from stream
            return
        except Exception:
            if attempt == attempts - 1:
                raise
            time.sleep(1.0)


def stream_chat_with_reasoning(
    client: OpenAI,
    model: str,
    messages: list[dict[str, Any]],
    *,
    temperature: float = 0.0,
    response_format: Optional[dict[str, Any]] = None,
    attempts: int = 2,
) -> Iterator[tuple[str, str]]:
    """从 OpenAI 兼容端点流式获取（内容, 推理）文本对。

    部分模型（如 DeepSeek）通过 ``delta.reasoning_content`` 字段暴露思维链内容，
    而 LangChain 的 ChatOpenAI 会丢弃该字段。此辅助函数同时保留两路流，
    以便前端展示推理过程。
    """

    kwargs: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "stream": True,
    }
    if response_format is not None:
        kwargs["response_format"] = response_format

    for attempt in range(attempts):
        try:
            stream = client.chat.completions.create(**kwargs)
            for chunk in stream:
                if not chunk.choices:
                    continue
                delta = chunk.choices[0].delta
                content = delta.content or ""
                reasoning = getattr(delta, "reasoning_content", None) or ""
                yield content, reasoning
            return
        except Exception:
            if attempt == attempts - 1:
                raise
            time.sleep(1.0)
