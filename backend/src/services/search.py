"""基于 Tavily 的网页搜索服务。"""

from __future__ import annotations

import logging
import time
from typing import Any, Optional

from langchain_community.utilities.tavily_search import TavilySearchAPIWrapper

from config import Configuration

logger = logging.getLogger(__name__)

MAX_TOKENS_PER_SOURCE = 2000
CHARS_PER_TOKEN = 4


class SearchService:
    """研究任务使用的搜索后端。"""

    def __init__(self, config: Configuration) -> None:
        self._config = config
        self._backend = config.search_api.value
        self._wrapper = None
        self._ddg = None

        if self._backend == "tavily":
            if not config.tavily_api_key:
                raise ValueError("TAVILY_API_KEY 未配置，请在 .env 中填写 Tavily API Key")
            self._wrapper = TavilySearchAPIWrapper(tavily_api_key=config.tavily_api_key)
        elif self._backend == "duckduckgo":
            from langchain_community.utilities.duckduckgo_search import DuckDuckGoSearchAPIWrapper

            self._ddg = DuckDuckGoSearchAPIWrapper()
        else:
            raise ValueError(f"暂不支持的搜索后端：{self._backend}（可用 tavily / duckduckgo）")

    def search(
        self,
        query: str,
        loop_count: int = 0,
    ) -> tuple[dict[str, Any], list[str], Optional[str], str]:
        """执行一次 Tavily 搜索并规范化响应数据。"""

        if self._backend == "duckduckgo":
            return self._search_duckduckgo(query)

        last_error: Exception | None = None
        for attempt in range(2):
            try:
                raw = self._wrapper.raw_results(  # type: ignore[union-attr]
                    query,
                    max_results=5,
                    search_depth="advanced",
                    include_answer=True,
                    include_raw_content=self._config.fetch_full_page,
                    include_images=False,
                )
                break
            except Exception as exc:  # 瞬时网络错误
                last_error = exc
                logger.warning("Tavily 搜索第 %d 次尝试失败：%s", attempt + 1, exc)
                time.sleep(1.0)
        else:
            raise last_error  # type: ignore[misc]

        results = raw.get("results") or []
        answer = raw.get("answer")
        notices: list[str] = []

        logger.info(
            "搜索后端=tavily 查询=%s 是否有答案=%s 结果数=%s",
            query,
            bool(answer),
            len(results),
        )

        payload: dict[str, Any] = {
            "results": results,
            "answer": answer,
            "backend": "tavily",
            "notices": notices,
        }
        return payload, notices, answer, "tavily"

    def _search_duckduckgo(
        self,
        query: str,
    ) -> tuple[dict[str, Any], list[str], Optional[str], str]:
        """执行一次 DuckDuckGo 搜索并规范化响应数据。"""

        raw_results = self._ddg.results(query, max_results=5)  # type: ignore[union-attr]
        results = [
            {
                "title": item.get("title") or item.get("link", ""),
                "url": item.get("link") or "",
                "content": item.get("snippet") or "",
                "raw_content": None,
            }
            for item in raw_results
            if item.get("link")
        ]
        logger.info("搜索后端=duckduckgo 查询=%s 结果数=%s", query, len(results))
        payload: dict[str, Any] = {
            "results": results,
            "answer": None,
            "backend": "duckduckgo",
            "notices": [],
        }
        return payload, [], None, "duckduckgo"


def deduplicate_and_format_sources(
    search_response: dict[str, Any],
    max_tokens_per_source: int = MAX_TOKENS_PER_SOURCE,
    *,
    fetch_full_page: bool = False,
) -> str:
    """格式化并去重搜索结果，供下游提示词使用。"""

    sources_list = search_response.get("results") or []
    unique: dict[str, dict[str, Any]] = {}
    for source in sources_list:
        url = source.get("url")
        if url and url not in unique:
            unique[url] = source

    formatted: list[str] = []
    for source in unique.values():
        title = source.get("title") or source.get("url", "")
        formatted.append(f"信息来源: {title}\n\n")
        formatted.append(f"URL: {source.get('url', '')}\n\n")
        formatted.append(f"信息内容: {source.get('content', '')}\n\n")

        if fetch_full_page:
            raw_content = source.get("raw_content") or ""
            char_limit = max_tokens_per_source * CHARS_PER_TOKEN
            if len(raw_content) > char_limit:
                raw_content = f"{raw_content[:char_limit]}... [truncated]"
            formatted.append(f"详细信息内容限制为 {max_tokens_per_source} 个 token: {raw_content}\n\n")

    return "".join(formatted).strip()


def format_sources(search_results: dict[str, Any] | None) -> str:
    """返回概括搜索来源的列表。"""

    if not search_results:
        return ""
    results = search_results.get("results") or []
    return "\n".join(
        f"* {item.get('title', item.get('url', ''))} : {item.get('url', '')}"
        for item in results
        if item.get("url")
    )


def prepare_research_context(
    search_result: dict[str, Any],
    answer_text: Optional[str],
    config: Configuration,
) -> tuple[str, str]:
    """为下游智能体构建结构化上下文与来源摘要。"""

    sources_summary = format_sources(search_result)
    context = deduplicate_and_format_sources(
        search_result,
        fetch_full_page=config.fetch_full_page,
    )
    if answer_text:
        context = f"AI直接答案：\n{answer_text}\n\n{context}"
    return sources_summary, context
