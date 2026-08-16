# LangChain Deep Researcher

使用 **LangChain** 重写的深度研究（Deep Research）项目，原项目
`helloagents-deepresearch`（基于 HelloAgents 框架）保持不动，本目录是一个全新实现，
API 契约与原版保持一致，原前端可直接使用。

## 架构

```
langchain-deepresearch/
├── backend/
│   ├── .env                  # 运行配置（LLM + 搜索）
│   ├── requirements.txt      # Python 依赖
│   └── src/
│       ├── main.py           # FastAPI 入口（/healthz, /research, /research/stream）
│       ├── agent.py          # 研究流程编排器（规划 -> 检索 -> 总结 -> 报告）
│       ├── config.py         # 环境变量配置
│       ├── llm.py            # ChatOpenAI（OpenAI 兼容端点，如 DeepSeek）
│       ├── prompts.py        # 提示词模板
│       ├── models.py         # 数据模型
│       ├── utils.py          # 通用工具
│       └── services/
│           ├── planner.py    # 任务规划（LangChain JSON 链）
│           ├── search.py     # Tavily 搜索
│           ├── summarizer.py # 任务总结（流式）
│           ├── reporter.py   # 最终报告
│           ├── notes.py      # 笔记工具（Markdown + 索引）
│           └── tool_events.py# 工具事件（前端 SSE 展示）
└── frontend/                 # 原 Vue 前端（源码复制，未含 node_modules）
```

研究流程：
1. **规划器**：将研究主题拆解为 3~5 个检索任务（JSON 结构化输出）；
2. **检索**：对每个任务调用 Tavily 搜索并整理上下文；
3. **总结**：基于检索结果流式生成任务总结，并同步到笔记；
4. **报告**：汇总所有任务总结，生成最终 Markdown 研究报告。

## 思考过程与执行步骤

后端通过 SSE 实时推送两类事件，前端网页会展示：

- `agent_step`（执行步骤）：规划、检索、总结、报告等每个阶段的状态，
  显示在页面顶部的流程时间线中；
- `agent_thought`（思考过程）：DeepSeek 流式返回的 `reasoning_content`
  推理片段，实时显示在「Agent 思考过程」面板中，按阶段（任务规划 /
  各任务 / 最终报告）分组归档，可展开查看或收起。

前端页面结构：状态栏下方为「Agent 思考过程」面板，其后是执行步骤时间线、
任务清单与最终报告。

## 环境要求

后端使用 conda 环境 `langchan1.2`（Python 3.12，已安装 LangChain 全家桶）。

```powershell
# 进入环境并安装缺失依赖（主要是 tavily-python）
C:\Users\1\.conda\envs\langchan1.2\python.exe -m pip install -r backend\requirements.txt
```

## 运行

### 后端

```powershell
cd backend
C:\Users\1\.conda\envs\langchan1.2\python.exe src\main.py
```

服务默认监听 `http://localhost:8000`，健康检查：`GET /healthz`。

### 前端

```powershell
cd frontend
npm install
npm run dev
```

浏览器打开 `http://localhost:5173`。如果只想用原版前端，直接运行
`helloagents-deepresearch\frontend` 即可，因为两个后端 API 契约一致。

## 配置说明（backend/.env）

- `LLM_*`：OpenAI 兼容的模型端点。示例为 DeepSeek（`deepseek-v4-flash` / `deepseek-chat`）。
- `SEARCH_API`：搜索后端名称（`tavily` / `duckduckgo` 等），**不要填 API Key**。
- `TAVILY_API_KEY`：Tavily 的 API Key。
- `NOTES_WORKSPACE`：笔记文件目录（默认 `backend/notes`）。

> 注意：原项目 `.env` 把 Tavily Key 误填进了 `SEARCH_API`，本项目的 `.env`
> 已按正确格式配置。

## 与 hello_agents 实现的差异

- 模型调用全部通过 LangChain `ChatOpenAI`（OpenAI 兼容协议），不再依赖 hello_agents；
- 规划器使用 `response_format=json_object` + 容错解析，兼容 DeepSeek 等不支持
  `json_schema` 的模型；
- 笔记工具改为独立的 Markdown 文件服务，由编排器显式调用并向前端发送
  `tool_call` 事件，交互效果与原版一致；
- 后端启动时强制 UTF-8 输出，避免中文 Windows 控制台（GBK）下 emoji 打印导致
  模型调用崩溃的问题；
- 任务默认串行执行，事件顺序稳定（原版为多线程并行）。
