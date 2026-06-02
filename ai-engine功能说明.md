# AI Engine 功能说明文档

> 最后更新：2026-05-09

---

## 一、项目概述

AI Engine 是一个基于 Python + FastAPI 的智能代码分析引擎，采用 **LangGraph 多智能体协作架构**，将源码文件转化为面向初学者的结构化学习文档。五个专业 Agent 按流水线协作——Planner 规划、Researcher 检索、Writer 撰写、Critic 评审、Extractor 提取——通过 Writer↔Critic 重试循环保证输出质量，最终生成符合 Java 后端契约的 JSON 载荷。

**技术栈：**
- Web 框架：FastAPI + Uvicorn
- 工作流引擎：LangGraph（StateGraph + 条件路由）
- LLM 调用：langchain-openai（ChatOpenAI，兼容 DashScope / DeepSeek / OpenAI）
- 提示词管理：YAML 集中存储 + 单例加载器
- 异步编排：asyncio + run_in_executor

**核心数据流：**
```
Java 后端 POST /api/v1/projects/analyze
  → FastAPI BackgroundTasks 提交异步任务
  → LangGraph 工作流：planner → researcher → writer → critic → extractor
  → JavaCallbackPayload（结构化 JSON）
  → HTTP 回调 Java 后端
  → 前端双屏阅读
```

---

## 二、核心功能模块

### 1. Planner Agent（规划节点）

**文件位置：** `app/services/agent_v2/nodes.py` → `planner_node`

**功能描述：** 调用 LLM 分析 AST 数据，为每个代码块和类生成结构化文档计划，标记优先级和技术难点。

**核心能力：**

| 能力 | 说明 |
|------|------|
| AST 结构理解 | 解析 AST 中的类、方法、字段等结构信息 |
| 优先级排序 | 将代码块按核心逻辑/辅助功能分级 |
| 技术难点预判 | 识别需要重点解释的技术概念（如注解、设计模式） |
| 结构化输出 | 生成包含 section_type / target_symbol / priority / key_points 的计划项 |

**输入 → 输出：** `ast_data` → `doc_plan`（追加合并）

---

### 2. Researcher Agent（检索节点）

**文件位置：** `app/services/agent_v2/nodes.py` → `researcher_node`

**功能描述：** 遍历文档计划，提取技术关键词，调用工具检索跨文件上下文和技术文档解释。

**核心能力：**

| 能力 | 说明 |
|------|------|
| 关键词提取 | 从计划项的 target_symbol 和 key_points 中提取检索词 |
| 技术文档检索 | 调用 `search_tech_docs` 工具获取框架/注解解释 |
| 依赖链查询 | 调用 `query_dependency` 工具获取类间调用关系 |
| 上下文聚合 | 将多次检索结果追加到 retrieved_contexts |

**输入 → 输出：** `doc_plan` + `ast_data` → `retrieved_contexts`（追加合并）

---

### 3. Writer Agent（撰写节点）

**文件位置：** `app/services/agent_v2/nodes.py` → `writer_node`

**功能描述：** 调用 LLM 融合代码结构与检索到的上下文，按优先级逐项生成面向初学者的 Markdown 解析草稿。

**核心能力：**

| 能力 | 说明 |
|------|------|
| 生活类比 | 用日常事物类比代码逻辑，降低理解门槛 |
| 踩坑提示 | 标注初学者易犯错误 |
| 上下文融合 | 将 Researcher 检索到的跨文件信息融入解释 |
| 重写响应 | 根据 Critic 反馈修改草稿，支持多轮迭代 |

**输入 → 输出：** `doc_plan` + `ast_data` + `retrieved_contexts` → `draft_content` + `qa_feedback`

---

### 4. Critic Agent（评审节点）

**文件位置：** `app/services/agent_v2/nodes.py` → `critic_node`

**功能描述：** 调用 LLM 对草稿进行多维度质量评审，决定通过或打回重写。

**核心能力：**

| 能力 | 说明 |
|------|------|
| 多维度审核 | 检查踩坑提示、结构完整性、符号覆盖度、最小长度 |
| 变量名核验 | 核对草稿中提到的变量名/方法名/类名是否在 AST 中真实存在 |
| 修改意见 | 不通过时返回具体修改建议，指导 Writer 重写 |
| 强制放行 | 重试次数耗尽时强制通过，防止无限循环 |

**审核逻辑：**
```
Critic LLM 返回结果
  ├─ 包含 "PASS" → 审核通过，清空 qa_feedback
  ├─ 不含 "PASS" 且 error_count + 1 < max_critic_retry → 打回重写
  └─ 不含 "PASS" 且 error_count + 1 >= max_critic_retry → 强制放行
```

**输入 → 输出：** `draft_content` + `ast_data` + `error_count` → `qa_feedback` + `error_count`

---

### 5. Extractor Agent（提取节点，防腐层）

**文件位置：** `app/services/agent_v2/nodes.py` → `extraction_node`

**功能描述：** 调用 LLM 将 Markdown 草稿强制转换为符合 Java 后端契约的结构化 JSON，采用多层回退保障输出合法性。

**核心能力：**

| 能力 | 说明 |
|------|------|
| 结构化输出 | 使用 `with_structured_output(JavaCallbackPayload)` 强制 LLM 输出合法 JSON |
| 手动解析回退 | structured_output 失败时，手动解析 LLM 原始 JSON 输出 + Pydantic 校验 |
| 硬编码兜底 | 两层均失败时返回最小合法载荷，保证 Java 后端一定能收到响应 |
| 行号对齐 | chunkList 中每个逻辑块绑定 startLine / endLine，前端据此实现源码对齐 |

**输入 → 输出：** `ast_data` + `retrieved_contexts` → `final_payload`

---

### 6. 工作流编排（Graph）

**文件位置：** `app/services/agent_v2/graph.py`

**功能描述：** 将 5 个节点组装为 LangGraph StateGraph，配置 Critic 后的条件路由，实现 Writer↔Critic 重试容错机制。

**工作流拓扑：**
```
START → planner → researcher → writer → critic
                                        ├─ rewrite → writer（循环，最多 3 次）
                                        ├─ extract → extractor → END
                                        └─ fallback → END（降级终止）
```

**条件路由规则（route_after_critic）：**

| 路由目标 | 条件 | 说明 |
|----------|------|------|
| `rewrite` | qa_feedback 非空 且 error_count < max | 草稿不合格，返回 Writer 重写 |
| `extract` | qa_feedback 为空 | 评审通过，进入 Extractor |
| `fallback` | error_count >= max | 重试耗尽，降级终止 |

**核心函数：**

| 函数 | 说明 |
|------|------|
| `run_agentic_analysis(project_id, file_path, ast_data)` | 入口函数，初始化 state 并执行编译后的图，返回 `final_payload` 字典 |

---

### 7. 任务服务与回调（Project Service）

**文件位置：** `app/services/project_service.py`

**功能描述：** 管理任务状态、后台执行 LangGraph 工作流、保证 Java 后端回调可靠性。

**核心能力：**

| 能力 | 说明 |
|------|------|
| 任务状态管理 | 基于内存字典 + asyncio.Lock 管理任务生命周期 |
| 异步执行 | 通过 `run_in_executor` 将同步的 `run_agentic_analysis` 放入线程池 |
| 绝对回调 | try-finally 保证 Java 后端一定能收到结果（成功或失败） |
| 进度推送 | 实时更新任务进度百分比和阶段说明 |
| 断点工具 | Checkpoint 读写函数（供 Chat 和 Tools 模块复用） |

---

### 8. 工具层（Tools）

**文件位置：** `app/services/agent_v2/tools.py`

**功能描述：** 为 Researcher Agent 提供可调用的检索工具，当前使用 Mock 数据，后续接入真实基座时只需替换函数实现。

| 工具 | 入参 | 当前实现 | 真实基座规划 |
|------|------|----------|-------------|
| `search_tech_docs` | query: str | 返回 Mock Spring 技术文档 | ChromaDB 向量检索 |
| `query_dependency` | class_name: str | 返回 Mock 三层调用链 | AST 解析器依赖图查询 |

---

### 9. 提示词管理（Prompt Manager）

**文件位置：** `app/core/prompt_manager.py` + `app/prompts/agent_prompts.yaml`

**功能描述：** 将所有 System Prompt 和 Few-shot 示例从业务代码中抽离，集中存储在 YAML 文件中。

**设计原则：**
- **配置与代码分离**：提示词修改无需改 Python 代码
- **单例 + 延迟加载**：YAML 只加载一次，首次调用时才读取
- **热更新**：开发阶段可调用 `reload_prompts()` 刷新缓存

**PromptManager API：**

| 函数 | 签名 | 说明 |
|------|------|------|
| `get_prompt` | `(role: str) -> str` | 获取指定角色的 system_prompt |
| `get_few_shots` | `(role: str) -> List[Dict]` | 获取指定角色的 few_shots 示例 |
| `get_full_role_config` | `(role: str) -> Dict` | 获取角色的完整配置 |
| `list_roles` | `() -> List[str]` | 列出所有可用角色名 |
| `reload_prompts` | `() -> None` | 强制重新加载 YAML |

---

## 三、API 接口

**基础路径：** `/api/v1/projects`

| 接口 | 方法 | 说明 |
|------|------|------|
| `/analyze` | POST | 提交 LangGraph 分析任务（异步后台执行） |
| `/tasks/{task_id}` | GET | 查询任务状态和进度 |
| `/test_agent_v2` | POST | 使用 Mock 数据测试完整流水线 |
| `/{project_id}/chat` | POST | 项目智能问答（SSE 流式） |

### POST /analyze

提交代码分析任务，LangGraph 多智能体流水线在后台异步执行，立即返回 task_id。完成后自动回调 Java 后端。

**请求体：**

```json
{
    "project_id": "16",
    "file_path": "src/main/java/com/example/controller/UserController.java",
    "ast_data": { ... }
}
```

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| project_id | string | 是 | 项目唯一标识符（由 Java 后端分配） |
| file_path | string | 是 | 当前分析的源码文件相对路径 |
| ast_data | object | 否 | AST 解析器输出的结构化数据，为空时使用 Mock 数据 |

**响应体：**

```json
{
    "task_id": "a1b2c3d4",
    "project_id": "16",
    "file_path": "src/main/java/com/example/controller/UserController.java",
    "status": "PENDING"
}
```

### GET /tasks/{task_id}

查询任务执行状态。

**响应体：**

```json
{
    "task_id": "a1b2c3d4",
    "status": "RUNNING",
    "progress": 45,
    "message": "LangGraph V2 分析启动...",
    "error": null,
    "output_dir": null,
    "elapsed_seconds": 120.5
}
```

| 状态值 | 说明 |
|--------|------|
| PENDING | 任务已提交，等待执行 |
| RUNNING | 正在执行 LangGraph 工作流 |
| SUCCESS | 执行成功，已回调 Java 后端 |
| FAILED | 执行失败，错误信息已回调 Java 后端 |

### POST /test_agent_v2

临时测试接口，使用内置 Mock 数据触发完整 LangGraph 流水线，返回符合 JavaCallbackPayload 规范的 JSON。适用于 Swagger UI / Postman 验证。

---

## 四、数据模型

### 工作流状态（DocGenerationState）

**文件位置：** `app/services/agent_v2/state.py`

LangGraph 各节点之间传递的共享状态，使用 TypedDict 定义。

| 分类 | 字段 | 类型 | 合并策略 | 说明 |
|------|------|------|----------|------|
| 输入 | `project_id` | str | 覆盖 | 项目 ID |
| 输入 | `file_path` | str | 覆盖 | 当前文件路径 |
| 输入 | `ast_data` | dict | 覆盖 | AST 解析数据 |
| 过程 | `doc_plan` | Annotated[list, operator.add] | 追加 | 文档生成计划 |
| 过程 | `retrieved_contexts` | Annotated[list, operator.add] | 追加 | 检索到的上下文 |
| 过程 | `draft_content` | str | 覆盖 | 当前草稿内容 |
| 过程 | `qa_feedback` | str | 覆盖 | 评审反馈（空=通过） |
| 过程 | `error_count` | int | 覆盖 | 重试计数器 |
| 输出 | `final_payload` | dict | 覆盖 | 最终载荷，符合 JavaCallbackPayload 结构 |

> 列表字段使用 `Annotated[List[Dict], operator.add]` 实现 LangGraph 标准的追加合并策略。

### Java 回调载荷（JavaCallbackPayload）

**文件位置：** `app/models/java_dto.py`

AI Engine 向 Java 后端回调时必须遵守的严格 JSON 契约，充当防腐层。

**顶层模型：**

| 字段 | 类型 | 说明 |
|------|------|------|
| `status` | str | 任务状态：success / failed |
| `filePath` | str | 当前分析的源码文件相对路径 |
| `fileList` | List[Dict] | 项目文件列表 |
| `chunkList` | List[FileChunkOutput] | 代码逻辑块列表 |
| `summaryList` | List[FileSummaryOutput] | 文件概要列表 |
| `faqList` | List[FileFaqOutput] | FAQ 列表 |
| `errorMessage` | Optional[str] | 错误信息（仅 failed 时有值） |

**子模型：**

| 模型 | 字段 | 用途 |
|------|------|------|
| `FileChunkOutput` | chunkTitle, explanation, startLine, endLine, beginnerTrap, isCoreLogic | 代码逻辑块，绑定行号实现前端源码对齐 |
| `FileSummaryOutput` | moduleName, oneLineSummary, lifeAnalogy | 文件概要 |
| `FileFaqOutput` | question, answer | 初学者 FAQ |

> `FileChunkOutput` 含 `model_validator` 确保 `endLine >= startLine`。
> `fileList` 使用 `List[Dict[str, Any]]` 而非强类型，因文件条目结构可能因项目类型不同而扩展。

### API 请求/响应模型

**文件位置：** `app/models/schemas.py`

| 模型 | 字段 | 用途 |
|------|------|------|
| `AnalyzeRequestV2` | project_id, file_path, ast_data | 分析请求体 |
| `AnalyzeResponseV2` | task_id, project_id, file_path, status | 异步提交响应 |
| `TaskStatusResponse` | task_id, status, progress, message, error, output_dir, elapsed_seconds | 任务状态查询响应 |

---

## 五、配置说明

**配置文件：** `.env`

### LLM 通用配置

| 配置项 | 说明 | 示例值 |
|--------|------|--------|
| LLM_API_KEY | LLM API 密钥 | sk-xxx |
| LLM_BASE_URL | LLM API 地址 | https://dashscope.aliyuncs.com/compatible-mode/v1 |
| LLM_DEFAULT_MODEL | 默认模型 | qwen3-32b |

### 多智能体配置（AI_ 前缀）

**配置类：** `app/core/config.py` → `AIConfig`

每个 Agent 节点可独立指定模型和温度，便于 A/B 测试不同模型组合。所有字段使用 `AI_` 前缀环境变量，与通用 `LLM_` 前缀隔离。

| 配置项 | 说明 | 默认值 |
|--------|------|--------|
| AI_PLANNER_MODEL | Planner 节点模型 | qwen3-max-2025-09-23 |
| AI_TEMPERATURE_PLANNER | Planner 温度 | 0.1 |
| AI_PLANNER_MAX_TOKENS | Planner 最大 token | 4096 |
| AI_RESEARCHER_MODEL | Researcher 节点模型 | qwen2.5-coder-32b-instruct |
| AI_TEMPERATURE_RESEARCHER | Researcher 温度 | 0.2 |
| AI_RESEARCHER_MAX_TOKENS | Researcher 最大 token | 2048 |
| AI_WRITER_MODEL | Writer 节点模型 | Moonshot-Kimi-K2-Instruct |
| AI_TEMPERATURE_WRITER | Writer 温度 | 0.7 |
| AI_WRITER_MAX_TOKENS | Writer 最大 token | 8192 |
| AI_CRITIC_MODEL | Critic 节点模型 | qwen3-max-2025-09-23 |
| AI_TEMPERATURE_CRITIC | Critic 温度 | 0.1 |
| AI_CRITIC_MAX_TOKENS | Critic 最大 token | 2048 |
| AI_EXTRACTOR_MODEL | Extractor 节点模型 | qwen2.5-coder-32b-instruct |
| AI_TEMPERATURE_EXTRACTOR | Extractor 温度 | 0.0 |
| AI_EXTRACTOR_MAX_TOKENS | Extractor 最大 token | 8192 |
| AI_MAX_CRITIC_RETRY | Writer↔Critic 最大重试次数 | 3 |
| AI_ENABLE_THINKING | 是否启用模型思考模式 | False |
| AI_API_KEY | Agent 专用 API Key（为空回退 LLM_API_KEY） | - |
| AI_BASE_URL | Agent 专用 Base URL（为空回退 LLM_BASE_URL） | - |

### 基础设施配置

| 配置项 | 说明 | 示例值 |
|--------|------|--------|
| DOCGEN_OUTPUT_DIR | 分析输出/断点存储目录 | ./storage/generated |
| PROJECT_STORAGE_PATH | 项目存储路径 | ../backend/easy_study_demo/storage/projects |
| JAVA_BACKEND_URL | Java 后端回调地址 | http://localhost:8080 |
| REDIS_HOST / PORT / PASSWORD | Redis 配置（SSE Token 鉴权） | localhost / 6379 / - |
| CHROMA_DB_PATH | ChromaDB 存储路径 | ./storage/chroma |

---

## 六、启动方式

```bash
# 进入 AI 引擎目录
cd g:\Ai_Project\projectStudyHelper\ai-engine

# 方式1：使用 uvicorn 启动
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload

# 方式2：直接运行
python app/main.py
```

启动后访问 `http://localhost:8000/docs` 可查看 Swagger API 文档。

---

## 七、与 Java 后端的集成

### 回调机制

AI 引擎在完成分析后，通过 `try-finally` 保证一定会回调 Java 后端：

**回调地址：** `POST {JAVA_BACKEND_URL}/internal/api/projects/{project_id}/complete`

**成功回调载荷：**
```json
{
    "status": "success",
    "filePath": "src/main/java/com/example/controller/UserController.java",
    "fileList": [
        {"filePath": "相对路径", "role": "controller", "importanceLevel": "高"}
    ],
    "chunkList": [
        {"chunkTitle": "查询全部用户", "explanation": "调用 Service 层获取所有用户数据并返回",
         "startLine": 12, "endLine": 18, "beginnerTrap": "返回值是 ResponseEntity 而非直接 List", "isCoreLogic": true}
    ],
    "summaryList": [
        {"moduleName": "UserController模块", "oneLineSummary": "提供用户管理的 RESTful API 接口",
         "lifeAnalogy": "就像餐厅的服务员，负责接待顾客并传递订单"}
    ],
    "faqList": [
        {"question": "@RestController 和 @Controller 有什么区别？",
         "answer": "@RestController = @Controller + @ResponseBody，所有方法返回值自动转 JSON"}
    ]
}
```

**失败回调载荷：**
```json
{
    "status": "failed",
    "filePath": "src/main/java/com/example/controller/UserController.java",
    "errorMessage": "LLM 调用超时"
}
```

### 数据流向

```
Java 后端 POST /analyze
  → AI Engine 异步执行 LangGraph 工作流
  → JavaCallbackPayload
  → HTTP POST 回调 Java 后端
  → 写入数据库
  → 前端双屏阅读
```

---

## 八、项目文件结构

```
ai-engine/
├── app/
│   ├── main.py                          # FastAPI 应用入口
│   ├── api/
│   │   └── v1/endpoints/
│   │       ├── project.py               # 分析任务 API（/analyze, /tasks, /test_agent_v2）
│   │       └── chat.py                  # 智能问答 API（SSE 流式）
│   ├── core/
│   │   ├── config.py                    # Settings + AIConfig 配置类
│   │   ├── prompt_manager.py            # YAML 提示词加载器
│   │   └── exceptions.py                # 全局异常处理
│   ├── models/
│   │   ├── schemas.py                   # API 请求/响应 Pydantic 模型
│   │   └── java_dto.py                  # Java 回调载荷 DTO（防腐层）
│   ├── services/
│   │   ├── project_service.py           # 任务管理 + V2 执行入口 + Java 回调
│   │   └── agent_v2/
│   │       ├── state.py                 # DocGenerationState 状态定义
│   │       ├── nodes.py                 # 5 个 Agent 节点（真实 LLM 调用）
│   │       ├── graph.py                 # StateGraph 组装 + run_agentic_analysis
│   │       ├── tools.py                 # 检索工具（当前 Mock）
│   │       └── mock_data.py             # 测试用 Mock 数据
│   ├── prompts/
│   │   └── agent_prompts.yaml           # 集中存储的 System Prompt + Few-shot
│   ├── tools/
│   │   └── __init__.py                  # Chat 工具注册表（get_file_dependencies）
│   └── utils/
│       ├── semantic_chunker/            # AST 解析器（供 Chat 工具使用）
│       ├── knowledge_engine/            # 知识提炼工具（供 Chat 工具使用）
│       └── doc_generation_engine/       # 文档生成工具（供 Chat 工具使用）
├── tests/
│   └── test_java_dto.py                 # java_dto 防腐层 16 项 pytest 测试
├── .env                                 # 环境变量配置
└── .env.example                         # 环境变量模板
```

---

## 九、已实现功能清单

| 功能模块 | 状态 | 说明 |
|----------|------|------|
| Planner Agent | ✅ 已完成 | 调用 LLM 分析 AST，生成结构化文档计划 |
| Researcher Agent | ✅ 已完成 | 根据计划调用工具检索上下文 |
| Writer Agent | ✅ 已完成 | 调用 LLM 生成白话解释 + 生活类比草稿 |
| Critic Agent | ✅ 已完成 | 调用 LLM 多维度审核，支持打回重写 |
| Extractor Agent | ✅ 已完成 | 调用 LLM + structured_output 生成 JavaCallbackPayload |
| Writer↔Critic 重试循环 | ✅ 已完成 | 最多 3 轮，超限强制放行 |
| LangGraph 工作流编排 | ✅ 已完成 | StateGraph + 条件路由 |
| 异步任务执行 | ✅ 已完成 | BackgroundTasks + run_in_executor |
| Java 后端绝对回调 | ✅ 已完成 | try-finally 保证必达 |
| 任务状态管理 | ✅ 已完成 | 内存字典 + asyncio.Lock |
| AI 配置中心 | ✅ 已完成 | AIConfig（AI_ 前缀），各节点独立模型/温度 |
| 提示词管理 | ✅ 已完成 | YAML 集中存储 + 单例加载器 |
| Java DTO 防腐层 | ✅ 已完成 | Pydantic 严格模型 + model_validator |
| 项目智能问答 | ✅ 已完成 | SSE 流式 + Function Calling |
| Swagger API 文档 | ✅ 已完成 | /docs 路径访问 |
| 健康检查 | ✅ 已完成 | /health 端点 |

---

## 十、待实现功能

| 功能模块 | 状态 | 说明 |
|----------|------|------|
| 真实检索基座 | 🚧 规划中 | 替换 Mock 工具为 ChromaDB 向量检索 + AST 依赖图查询 |
| 多文件批量分析 | 🚧 规划中 | 支持一次请求分析整个项目而非单文件 |
| 更多语言 AST | 🚧 规划中 | C/C++、Rust、Ruby、PHP 等 |
| 分布式分析 | 🚧 规划中 | 支持多节点并行分析超大项目 |
| 分析结果缓存 | 🚧 规划中 | Redis 缓存热点分析结果 |
