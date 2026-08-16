"""FastAPI 入口，通过 HTTP 对外提供 LangChain 深度研究服务。"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Dict, Iterator, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))

# 在 Windows 上确保控制台使用 UTF-8，避免 emoji/日志文本导致服务崩溃
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env", override=False)

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from loguru import logger
from pydantic import BaseModel, Field

from agent import DeepResearchAgent
from config import Configuration, SearchAPI

logger.add(
    sys.stderr,
    level="INFO",
    format="<green>{time:YYYY-MM-DD HH:mm:ss}</green> | <level>{level: <4}</level> | "
    "<cyan>{file}:{line}</cyan> | <level>{message}</level>",
    colorize=True,
)


class ResearchRequest(BaseModel):
    """触发一次研究运行的请求体。"""

    topic: str = Field(..., description="用户提供的研究主题")
    search_api: SearchAPI | None = Field(
        default=None,
        description="覆盖环境变量中配置的默认搜索后端",
    )


class ResearchResponse(BaseModel):
    """包含生成报告与结构化任务的 HTTP 响应。"""

    report_markdown: str = Field(..., description="Markdown 格式的研究报告")
    todo_items: list[dict[str, Any]] = Field(default_factory=list)


def _mask_secret(value: Optional[str], visible: int = 4) -> str:
    """脱敏敏感令牌，仅保留首尾若干字符。"""

    if not value:
        return "unset"
    if len(value) <= visible * 2:
        return "*" * len(value)
    return f"{value[:visible]}...{value[-visible:]}"


def _build_config(payload: ResearchRequest) -> Configuration:
    overrides: Dict[str, Any] = {}
    if payload.search_api is not None:
        overrides["search_api"] = payload.search_api
    return Configuration.from_env(overrides=overrides)


def create_app() -> FastAPI:
    """构建 FastAPI 应用。"""

    app = FastAPI(title="LangChain Deep Researcher")

    config = Configuration.from_env()
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[origin.strip() for origin in config.cors_origins.split(",") if origin.strip()],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.on_event("startup")
    def log_startup_configuration() -> None:
        logger.info(
            "LangChain 深度研究配置已加载：provider={} model={} base_url={} "
            "search_api={} max_loops={} fetch_full_page={} api_key={}".format(
                config.llm_provider,
                config.resolved_model(),
                config.llm_base_url or "unset",
                config.search_api.value,
                config.max_web_research_loops,
                config.fetch_full_page,
                _mask_secret(config.llm_api_key),
            )
        )

    @app.get("/healthz")
    def health_check() -> Dict[str, str]:
        return {"status": "ok"}

    @app.post("/research", response_model=ResearchResponse)
    def run_research(payload: ResearchRequest) -> ResearchResponse:
        try:
            agent = DeepResearchAgent(config=_build_config(payload))
            result = agent.run(payload.topic)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except Exception as exc:  # pragma: no cover - 防御性兜底
            raise HTTPException(status_code=500, detail="研究失败") from exc

        todo_payload = [
            {
                "id": item.id,
                "title": item.title,
                "intent": item.intent,
                "query": item.query,
                "status": item.status,
                "summary": item.summary,
                "sources_summary": item.sources_summary,
                "note_id": item.note_id,
                "note_path": item.note_path,
            }
            for item in result.todo_items
        ]
        return ResearchResponse(
            report_markdown=(result.report_markdown or result.running_summary or ""),
            todo_items=todo_payload,
        )

    @app.post("/research/stream")
    def stream_research(payload: ResearchRequest) -> StreamingResponse:
        try:
            agent = DeepResearchAgent(config=_build_config(payload))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        def event_iterator() -> Iterator[str]:
            try:
                for event in agent.run_stream(payload.topic):
                    yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
            except Exception as exc:  # pragma: no cover - 防御性兜底
                logger.exception("流式研究失败")
                error_payload = {"type": "error", "detail": str(exc)}
                yield f"data: {json.dumps(error_payload, ensure_ascii=False)}\n\n"

        return StreamingResponse(
            event_iterator(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "Connection": "keep-alive"},
        )

    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=8000,
        reload=True,
        log_level="info",
    )
