"""LangChain 深度研究助手的配置。"""

from __future__ import annotations

import os
from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, Field


class SearchAPI(str, Enum):
    TAVILY = "tavily"
    DUCKDUCKGO = "duckduckgo"
    PERPLEXITY = "perplexity"
    SEARXNG = "searxng"


class Configuration(BaseModel):
    """从环境变量加载的运行时配置。"""

    # 大模型（LLM）
    llm_provider: str = Field(default="deepseek", description="提供者标识（仅用于展示）")
    llm_model_id: Optional[str] = Field(default=None, description="模型标识")
    llm_api_key: Optional[str] = Field(default=None, description="大模型接口的 API 密钥")
    llm_base_url: Optional[str] = Field(default=None, description="OpenAI 兼容的服务地址")
    llm_timeout: int = Field(default=60, description="请求超时时间（秒）")

    # 搜索
    search_api: SearchAPI = Field(default=SearchAPI.TAVILY, description="搜索后端")
    tavily_api_key: Optional[str] = Field(default=None, description="Tavily API 密钥")

    # 研究行为
    max_web_research_loops: int = Field(default=3, description="研究深度")
    fetch_full_page: bool = Field(default=True, description="是否包含网页原始内容")
    strip_thinking_tokens: bool = Field(default=True, description="是否移除 <think> 思考块")

    # 笔记
    enable_notes: bool = Field(default=True, description="将任务进度持久化到笔记")
    notes_workspace: str = Field(default="./notes", description="笔记文件目录")

    # 服务端
    host: str = Field(default="0.0.0.0")
    port: int = Field(default=8000)
    cors_origins: str = Field(
        default="http://localhost:5173,http://localhost:3000",
        description="逗号分隔的 CORS 允许来源",
    )
    log_level: str = Field(default="INFO")

    @classmethod
    def from_env(cls, overrides: Optional[dict[str, Any]] = None) -> "Configuration":
        """从环境变量构建配置，支持可选覆盖项。"""

        raw: dict[str, Any] = {}

        env_map = {
            "llm_provider": "LLM_PROVIDER",
            "llm_model_id": "LLM_MODEL_ID",
            "llm_api_key": "LLM_API_KEY",
            "llm_base_url": "LLM_BASE_URL",
            "llm_timeout": "LLM_TIMEOUT",
            "search_api": "SEARCH_API",
            "tavily_api_key": "TAVILY_API_KEY",
            "max_web_research_loops": "MAX_WEB_RESEARCH_LOOPS",
            "fetch_full_page": "FETCH_FULL_PAGE",
            "strip_thinking_tokens": "STRIP_THINKING_TOKENS",
            "enable_notes": "ENABLE_NOTES",
            "notes_workspace": "NOTES_WORKSPACE",
            "host": "HOST",
            "port": "PORT",
            "cors_origins": "CORS_ORIGINS",
            "log_level": "LOG_LEVEL",
        }

        for field_name, env_key in env_map.items():
            value = os.getenv(env_key)
            if value is not None:
                raw[field_name] = value

        if overrides:
            for key, value in overrides.items():
                if value is not None:
                    raw[key] = value

        return cls(**raw)

    def resolved_model(self) -> str:
        """返回配置的模型 ID，若未配置则返回合理的默认值。"""

        return self.llm_model_id or "deepseek-chat"
