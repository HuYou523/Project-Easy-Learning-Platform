# ProjectStudyHelper 系统架构文档

> 最后更新：2026-06-05 | 架构版本：LangGraph 多智能体 v6 (格式检查器 + 调用树 + 双路混合检索)

## 1. 系统总览

ProjectStudyHelper 是一个 **AI 驱动的项目学习助手**，用户上传代码项目（ZIP/GitHub），系统自动解析源码、提取知识、生成面向初学者的学习文档，并提供沉浸式三栏联动阅读体验。

```
┌──────────────────────────────────────────────────────────────────────────┐
│                          用户浏览器 (Vue 3)                              │
│  ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌──────────────┐ ┌──────────┐ │
│  │ 项目列表  │ │ 上传导入  │ │ 进度追踪  │ │ 三栏沉浸工作区│ │ 智能问答  │ │
│  └──────────┘ └──────────┘ └──────────┘ └──────────────┘ └──────────┘ │
└──────────────────────────┬───────────────────────────────────────────────┘
                           │ HTTP / SSE (SseEmitter)
                           ▼
┌──────────────────────────────────────────────────────────────────────────┐
│                     Java 后端 (Spring Boot 3)                           │
│  ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌──────────────┐ │
│  │ 项目管理  │ │ 文件服务  │ │ 文档服务  │ │ SSE 代理  │ │ AI引擎客户端  │ │
│  └──────────┘ └──────────┘ └──────────┘ └──────────┘ └──────────────┘ │
│  ┌──────────┐ ┌──────────────────────────────────────────────────────┐ │
│  │ 内部回调  │ │ MySQL: project / project_file / file_chunk / ...    │ │
│  └──────────┘ └──────────────────────────────────────────────────────┘ │
└──────────────────────────┬───────────────────────────────────────────────┘
                           │ HTTP (REST API)
                           ▼
┌──────────────────────────────────────────────────────────────────────────┐
│                     AI 引擎 (Python FastAPI)                            │
│  ┌──────────────────────────────────────────────────────────────────┐  │
│  │         LangGraph 多智能体流水线 (带 Researcher 快速旁路)         │  │
│  │  Planner ─┬─(简单文件)──→ Writer → Critic → Extractor              │  │
│  │            └─(正常文件)──→ Researcher ─→ Writer → Critic → Extractor│  │
│  └──────────────────────────────────────────────────────────────────┘  │
│  ┌──────────┐ ┌──────────────┐ ┌──────────┐ ┌──────────┐ ┌──────────┐ │
│  │ 语义切片器│ │ GraphRAG检索 │ │一致性仲裁 │ │ 文档缓存  │ │ 智能问答  │ │
│  │Tree-sitter│ │NetworkX+Chroma│ │Consistency│ │ Redis 7d │ │ Function │ │
│  │ AST解析   │ │ 混合检索     │ │ Checker  │ │ 过期     │ │ Calling   │ │
│  └──────────┘ └──────────────┘ └──────────┘ └──────────┘ └──────────┘ │
└──────────────────────────────────────────────────────────────────────────┘
```

## 2. 三层架构详解

### 2.1 前端层 — Vue 3 + Element Plus

**技术栈**：Vue 3.4 + Vite 5 + Element Plus 2.7 + Pinia 3 + Vue Router 4 + Monaco Editor 0.55 + Tippy.js + markdown-it

#### 页面与组件

| 文件 | 路由 | 职责 |
|------|------|------|
| [AppLayout.vue](file:///g:/Ai_Project/projectStudyHelper/frontend/src/components/AppLayout.vue) | `/` | 全局布局：顶部导航栏 + `<router-view>` |
| [ProjectListView.vue](file:///g:/Ai_Project/projectStudyHelper/frontend/src/views/ProjectListView.vue) | `/` | 项目卡片列表、导入入口、状态标签（排队/拉取/解析/完成/失败）、删除确认 |
| [UploadView.vue](file:///g:/Ai_Project/projectStudyHelper/frontend/src/views/UploadView.vue) | — | 上传页面（当前通过 ImportModal 弹窗替代） |
| [ProgressView.vue](file:///g:/Ai_Project/projectStudyHelper/frontend/src/views/ProgressView.vue) | `/progress/:projectId` | 解析进度实时追踪：环形进度条 + 四阶段步骤条 + 实时日志终端 |
| [ProjectWorkspaceView.vue](file:///g:/Ai_Project/projectStudyHelper/frontend/src/views/ProjectWorkspaceView.vue) | `/workspace/:projectId` | **三栏沉浸式工作区**：左栏文件树 + 中栏源码/总览 + 右栏 AI 解析面板 |
| [ChatView.vue](file:///g:/Ai_Project/projectStudyHelper/frontend/src/views/ChatView.vue) | `/chat/:projectId` | 项目智能问答（SSE 流式响应 + Function Calling 工具调用展示） |
| [ImportModal.vue](file:///g:/Ai_Project/projectStudyHelper/frontend/src/components/ImportModal.vue) | — | 项目导入弹窗：ZIP 上传 / GitHub URL + 高级选项（new/force/resume）+ 重复检测 |
| [ApiDocViewer.vue](file:///g:/Ai_Project/projectStudyHelper/frontend/src/components/ApiDocViewer.vue) | — | Markdown 渲染组件（项目总览用）：markdown-it 解析 + highlight.js + 术语悬浮提示 |
| [MarkdownRenderer.vue](file:///g:/Ai_Project/projectStudyHelper/frontend/src/components/MarkdownRenderer.vue) | — | 旧版渲染组件（保留兼容） |

#### 工具与状态管理

| 文件 | 职责 |
|------|------|
| [api/project.js](file:///g:/Ai_Project/projectStudyHelper/frontend/src/api/project.js) | 统一 API 层，封装所有后端接口调用（axios 实例，baseURL=/api/v1，30s 超时） |
| [utils/treeBuilder.js](file:///g:/Ai_Project/projectStudyHelper/frontend/src/utils/treeBuilder.js) | 扁平文件列表 → el-tree 嵌套树形结构，O(N) 单次遍历 + Map 缓存 |
| [stores/termStore.js](file:///g:/Ai_Project/projectStudyHelper/frontend/src/stores/termStore.js) | Pinia Store：术语词典加载 + HTML 文本术语拦截替换（`<span class="dict-tooltip">`） |

#### SSE 连接架构

```
Vue EventSource
    │
    │  GET /api/v1/projects/{id}/progress/stream
    ▼
Java SseEmitter (180s 超时)
    ├── 15s 心跳: comment("keep-alive")
    ├── 3s 轮询: queryProgress() → Python /tasks/{id}
    └── 终态检测: SUCCESS/FAILED → emitter.complete()
         │
         ▼
    指数退避重连 (1s→2s→4s→8s→16s, 最多5次)
         │
         ▼
    降级方案: 轮询模式 (3s 间隔, queryProgress API)
```

#### 核心交互流程

```
用户上传 ZIP → 进度页实时追踪（SSE 代理模式） → 进入三栏沉浸式工作区
                                                              ↓
                                                    左栏: 文件目录树 + 全局总览入口
                                                    中栏: Monaco 源码编辑器 / Markdown 总览
                                                    右栏: AI 解析卡片（概要 + 逻辑块 + FAQ）
                                                    点击右栏逻辑块 → 中栏高亮对应行 + 暗化非目标行
```

#### 三栏工作区双屏联动

[ProjectWorkspaceView.vue](file:///g:/Ai_Project/projectStudyHelper/frontend/src/views/ProjectWorkspaceView.vue) 是核心交互页面：

- **左栏**（250px）：全局总览入口 + el-tree 文件目录树（重要性标签 高/中/低）
- **中栏**（弹性宽度）：Monaco Editor 只读源码 / MarkdownRenderer 项目总览文档
- **右栏**（450px）：AI 解析面板 — 浅色简约风，柔和灰蓝色系
  - 概要卡片（模块名 + 一句话概括 + 类比）
  - 逻辑块列表（核心🔥/辅助📎 标签 + Markdown 调用树 + 避坑提示）
  - FAQ 折叠面板
  - 术语悬浮提示（Tippy.js）
  - **无 Mermaid 依赖**：调用树用原生 Markdown 缩进列表渲染，零 JS 图表开销
- **联动机制**：点击右栏逻辑块 → Monaco 高亮对应行范围 + 暗化非目标行 + 滚动到目标行

### 2.2 后端层 — Spring Boot 3 + MyBatis-Plus

**技术栈**：Spring Boot 3 + MyBatis-Plus + MySQL + Redis + Knife4j (Swagger)

#### 控制器层

| 控制器 | 路径前缀 | 职责 |
|--------|----------|------|
| [ProjectController](file:///g:/Ai_Project/projectStudyHelper/backend/easy_study_demo/src/main/java/com/example/easy_study_demo/controller/ProjectController.java) | `/api/v1/projects` | 项目导入（ZIP/GitHub）、进度查询、**SSE 进度推送（SseEmitter）**、项目列表/删除、SSE Token 生成 |
| [ProjectDocController](file:///g:/Ai_Project/projectStudyHelper/backend/easy_study_demo/src/main/java/com/example/easy_study_demo/controller/ProjectDocController.java) | `/api/v1/projects/{id}/docs` | 文档目录树、文档内容读取、双屏联动数据、源码读取 |
| [ProjectFileController](file:///g:/Ai_Project/projectStudyHelper/backend/easy_study_demo/src/main/java/com/example/easy_study_demo/controller/ProjectFileController.java) | `/api/v1/projects/{id}/files` | 源码文件列表、文件详情聚合、**工作区初始化数据**、**文件工作区详情**、自动扫描源码目录 |
| [TermDictionaryController](file:///g:/Ai_Project/projectStudyHelper/backend/easy_study_demo/src/main/java/com/example/easy_study_demo/controller/TermDictionaryController.java) | `/api/v1/terms` | 术语词典（悬浮提示用） |
| [AiCallbackController](file:///g:/Ai_Project/projectStudyHelper/backend/easy_study_demo/src/main/java/com/example/easy_study_demo/controller/AiCallbackController.java) | `/api/callback/ai` | AI 引擎进度回调（状态同步） |
| [InternalProjectController](file:///g:/Ai_Project/projectStudyHelper/backend/easy_study_demo/src/main/java/com/example/easy_study_demo/controller/InternalProjectController.java) | `/internal/api/projects` | **内部回调**：AI 引擎完成后的数据落库 |

#### SSE 进度推送机制

[ProjectController.streamProgress()](file:///g:/Ai_Project/projectStudyHelper/backend/easy_study_demo/src/main/java/com/example/easy_study_demo/controller/ProjectController.java#L54-L107) 返回 `SseEmitter`，核心参数：

| 参数 | 值 | 说明 |
|------|-----|------|
| 超时时间 | `180_000L` (3 分钟) | 覆盖单文件 1~2 分钟解析耗时 |
| 心跳间隔 | `15s` | 防止 Nginx/浏览器因空闲断连 |
| 轮询间隔 | `3s` | 定时查询 Python 端进度并推送 |
| 连接管理 | `ConcurrentHashMap<Long, SseEmitter>` | 同 projectId 新连接自动替换旧连接 |
| 终态处理 | SUCCESS/FAILED → `emitter.complete()` | 自动关闭连接并取消定时任务 |
| 调度器 | `ScheduledExecutorService` (daemon 线程) | 心跳和轮询共用，核心线程数=CPU 核数 |

#### 数据模型

```
project (项目主表)
  ├── id, github_url, source_type, source_path, file_hash
  ├── project_name, tech_stack, core_components, summary
  ├── status (0排队/1拉取/2解析/3完成/4失败)
  ├── is_standard, document_path
  └── created_at, updated_at

project_file (源码文件表)
  ├── id, project_id, file_path (相对路径)
  ├── role (启动入口/核心模块/业务服务/配置文件/核心路由/数据模型/工具类/测试文件)
  ├── importance_level (高/中/低)
  └── created_at

file_chunk (代码逻辑块表)
  ├── id, file_id (→ project_file.id)
  ├── chunk_title, explanation, beginner_trap
  ├── start_line, end_line (1-based)
  └── is_core_logic

file_summary (文件概要表)
  ├── id, file_id
  ├── module_name, one_line_summary, life_analogy
  └──

file_faq (文件FAQ表)
  ├── id, file_id
  ├── question, answer
  └──

ai_parse_task (解析任务表)
  ├── id, project_id, python_task_id
  ├── status (PENDING/RUNNING/SUCCESS/FAILED)
  ├── progress (0-100), message
  ├── doc_result_path, error_message
  └── create_time, update_time

term_dictionary (术语词典表)
  ├── id, term_keyword, definition
  └──

user_progress (用户学习进度表)
  └── id, user_id, project_id, ...
```

#### 服务层

| 服务 | 职责 |
|------|------|
| [ProjectServiceImpl](file:///g:/Ai_Project/projectStudyHelper/backend/easy_study_demo/src/main/java/com/example/easy_study_demo/service/impl/ProjectServiceImpl.java) | 项目导入（ZIP/GitHub）、重复检测（fileHash MD5/CommitSHA）、AI 引擎调度（`@Async` 异步）、完成回调数据落库（fileList/chunkList/summaryList/faqList/termList）、SSE Token 生成（Redis 5分钟过期）、项目删除 |
| [ProjectDocServiceImpl](file:///g:/Ai_Project/projectStudyHelper/backend/easy_study_demo/src/main/java/com/example/easy_study_demo/service/impl/ProjectDocServiceImpl.java) | 文档目录树构建（固定文档 + 模块目录扫描）、Markdown 内容读取、双屏联动数据聚合、源码读取、路径安全校验（防目录穿越） |
| [ProjectFileServiceImpl](file:///g:/Ai_Project/projectStudyHelper/backend/easy_study_demo/src/main/java/com/example/easy_study_demo/service/impl/ProjectFileServiceImpl.java) | 文件详情聚合（源码 + chunks + summary + faq）、**工作区初始化数据聚合**（项目信息 + 全局总览 + 文件列表）、**文件工作区详情聚合**、磁盘源码读取、缺失文件自动补录 |
| [ProjectTutorServiceImpl](file:///g:/Ai_Project/projectStudyHelper/backend/easy_study_demo/src/main/java/com/example/easy_study_demo/service/impl/ProjectTutorServiceImpl.java) | AI 解析任务管理、SSE Token 鉴权 |
| [TermDictionaryServiceImpl](file:///g:/Ai_Project/projectStudyHelper/backend/easy_study_demo/src/main/java/com/example/easy_study_demo/service/impl/TermDictionaryServiceImpl.java) | 术语词典 CRUD |
| [UserProgressServiceImpl](file:///g:/Ai_Project/projectStudyHelper/backend/easy_study_demo/src/main/java/com/example/easy_study_demo/service/impl/UserProgressServiceImpl.java) | 用户学习进度追踪 |

#### 基础设施

| 组件 | 用途 |
|------|------|
| [AiEngineClient](file:///g:/Ai_Project/projectStudyHelper/backend/easy_study_demo/src/main/java/com/example/easy_study_demo/client/AiEngineClient.java) | HTTP 客户端，调用 AI 引擎 REST API（提交任务/查询进度），**ConnectTimeout=5s, ReadTimeout=15s** |
| [ProjectStorageConfig](file:///g:/Ai_Project/projectStudyHelper/backend/easy_study_demo/src/main/java/com/example/easy_study_demo/config/ProjectStorageConfig.java) | 项目文件存储路径配置（base-path: `./storage/projects`） |
| [Redis](file:///g:/Ai_Project/projectStudyHelper/backend/easy_study_demo/src/main/resources/application.yml) | SSE Token 临时存储与鉴权（5分钟过期） |
| [MySQL](file:///g:/Ai_Project/projectStudyHelper/backend/easy_study_demo/src/main/resources/application.yml) | 全部业务数据持久化（端口 3307，数据库 `easy_read_db`） |
| [GitUtils](file:///g:/Ai_Project/projectStudyHelper/backend/easy_study_demo/src/main/java/com/example/easy_study_demo/utils/GitUtils.java) | Git 仓库克隆、Commit SHA 获取、项目名提取 |
| [ZipUtils](file:///g:/Ai_Project/projectStudyHelper/backend/easy_study_demo/src/main/java/com/example/easy_study_demo/utils/ZipUtils.java) | ZIP 解压（根目录检测）、MD5 计算、项目名提取 |

### 2.3 AI 引擎层 — Python FastAPI

**技术栈**：FastAPI + LangGraph + LangChain-OpenAI + Tree-sitter + Pydantic + httpx + ChromaDB + SQLite FTS5 + NetworkX + Redis

#### API 接口

| 端点 | 方法 | 路由 | 职责 |
|------|------|------|------|
| 分析任务 | POST | `/api/v1/projects/analyze` | 提交 V2 LangGraph 分析任务（后台异步执行），自动调用 SemanticChunker 解析源码 |
| 任务进度 | GET | `/api/v1/projects/tasks/{task_id}` | 查询任务进度 |
| V2 测试 | POST | `/api/v1/projects/test_agent_v2` | LangGraph 流水线测试（Mock 数据） |
| 智能问答 | POST | `/api/v1/projects/{project_id}/chat` | 项目智能问答（SSE 流式响应 + Function Calling） |
| 健康检查 | GET | `/health` | 健康检查 |

> **注意**：V2 调试接口 `/api/v2/*` 和 V1 遗留引擎（`knowledge_engine`、`doc_generation_engine`）已移除，统一收敛到 `/api/v1` 生产路径。

#### LangGraph 多智能体流水线

```
输入: project_id, file_path, ast_data
                    │
                    ▼
┌────────────────────────────────────────────────────────────────────────────┐
│ LangGraph StateGraph                                                      │
│                                                                           │
│  ┌──────────┐                                                             │
│  │ Planner  │  规划分析，输出 doc_plan + complexity 标记                    │
│  └────┬─────┘                                                             │
│       │                                                                    │
│  ┌────┴──────────────────┐                                                 │
│  │ route_after_planner    │  ← 确定性白盒分析，不依赖 LLM                   │
│  │ _is_absolutely_simple  │                                                │
│  └────┬──────────┬───────┘                                                 │
│       │简单文件    │正常文件                                               │
│       ▼            ▼                                                       │
│  ┌─────────┐   ┌────────────┐                                              │
│  │ Writer  │   │ Researcher │  ← GraphRAG 混合检索（NetworkX + Chroma + FTS5)│
│  │         │   │            │    独立检索循环 + Redis 缓存 + RRF 双路融合     │
│  └────┬────┘   └──────┬─────┘                                              │
│       │                │                                                    │
│       └────────┬───────┘                                                    │
│                ▼                                                            │
│          ┌─────────┐                                                       │
│          │ Writer  │  融合 AST + 检索结果生成 Markdown 草稿                  │
│          └────┬────┘                                                       │
│               ▼                                                            │
│          ┌─────────┐                                                       │
│          │ Critic  │  格式检查器（E0精确匹配），最多重试 2 次                  │
│          └────┬────┘                                                       │
│     ┌─────────┴──────────┐                                                 │
│     │                    │                                                 │
│  质量达标             质量不达标 && 未达最大重试                              │
│     │                    │                                                 │
│     ▼                    ▼                                                 │
│ ┌───────────┐    ┌────────────┐                                             │
│ │ Extractor │    │  重写循环   │  ← 回到 Writer 修改                        │
│ │ 结构化输出 │    │ (back to   │                                             │
│ │ Java DTO  │    │  Writer)   │                                             │
│ └───────────┘    └────────────┘                                             │
│                                                                           │
│ 之后: ConsistencyChecker (跨文件术语仲裁)                                   │
│       → Java 后端回调                                                      │
│                                                                           │
│  输出: JavaCallbackPayload (符合 Java 端 CompleteRequestDTO 契约)           │
└────────────────────────────────────────────────────────────────────────────┘
```

#### 2.3.2.1 Planner — 文档大纲规划与分流决策

**是什么**：Planner 是流水线的起点，负责分析 AST 数据，生成结构化的文档大纲，并做确定性白盒分析决定是否走快速旁路。

**怎么做**：

Planner 从 `agent_prompts.yaml` 加载 system_prompt，当前采用 **"字段规范化契约"** 设计，要求 LLM 输出严格遵循以下结构：

```yaml
# agent_prompts.yaml — Planner 输出契约
## 字段规范化契约 (绝对红线)
1. global_summary_focus 必须套用公式：
   "作为 [架构分层] 的 [角色定义]，其核心通过调度 [关键依赖集合] 来完成 [核心业务闭环/技术目的]。"
2. description 必须套用公式：
   "负责 [操作对象] 的 [具体动作]，核心包含 [关键步骤]，不涉及 [边界外逻辑]。"
3. key_points 必须是带有精确前缀的检索指令（每条不超过 20 字）：
   - [Call] 类名.方法名 + 需要查明的具体契约
   - [Concept] 框架组件名/业务名词 + 需要查明的底层机制
   - [State] 实体/状态字段 + 需要查明的变异规则
   - 对于低复杂度模块，强制输出：["[Skip] 无需深度检索"]
```

**输出结构**：`{ file_role, complexity, global_summary_focus, tasks: [{ target, type, importance, description, key_points }] }`

**复杂度判定基准**：
- `low`：纯内存计算 / Getter/Setter，无外部调用
- `medium`：1-2 个外部调用，逻辑线性
- `high`：分布式事务注解 或 ≥3 个外部依赖

**Planner 路由规则**（[route_after_planner](file:///g:/Ai_Project/projectStudyHelper/ai-engine/app/services/agent_v2/graph.py#L254-L278)）— 确定性白盒分析，不依赖 LLM：

```
_is_absolutely_simple_file(ast_data)
  ├── 纯接口/抽象类：无 method 实现 → 跳过 Researcher，直接 Writer
  ├── 零外部依赖 DTO：所有 method 的 calls 为空 → 跳过 Researcher，直接 Writer
  └── 含 method 且有 calls → 走完整 Researcher 检索
```

**为什么这样做**：

| 决策 | 原因 |
|------|------|
| 字段规范化契约 | LLM 自由发挥输出的 key_points 格式不稳定，规范化为 [Call]/[Concept]/[State] 前缀后，Researcher 可精确路由到正确的检索工具 |
| 确定性白盒替代 LLM 判断 | `_is_absolutely_simple_file` 只用客观字段做数学判定，可证明正确 |
| complexity 三档分级 | 控制 Critic 后续检查力度。low 只查格式，medium 额外查自洽性，high 全量检查 |

---

#### 2.3.2.2 Researcher — 独立检索循环 + Redis 语义缓存

**是什么**：Researcher 根据 Planner 输出的 `key_points`，为每个检索点执行独立的缓存-检索-裁判-重试循环，并通过 `asyncio.gather` 并发执行。

**怎么做**：

Researcher 采用 **"缓存前置 + 2 次动态重试 + 并发"** 架构：

```
每个 key_point 独立执行 _process_single_keypoint()：

  0. Redis cache_get(key_point) → 命中 → 直接返回（零 LLM 调用）
  1. search_tech_docs() / query_dependency() 工具检索
  2. retrieval_judge LLM 裁判评估 quality
  3. is_sufficient=True  → cache_set() → 返回 distilled_content
  4. is_sufficient=False → new_query 重试（最多 2 次）
  5. 重试耗尽 → 防御性兜底文本

所有 key_point 通过 asyncio.gather(*tasks) 并发执行
```

**代码核心**：

```python
async def _process_single_keypoint(item: Dict) -> Optional[Dict]:
    # 0. Redis 缓存
    cached = await cache_get(original_concept)
    if cached: return cached

    current_query = query
    for attempt in range(1, MAX_RETRIES + 1):  # MAX_RETRIES = 2
        raw_content = search_tech_docs(current_query)
        evaluation = await _evaluate_retrieval(...)  # retrieval_judge LLM

        if evaluation.is_sufficient:
            asyncio.create_task(cache_set(original_concept, distilled))
            return {"content": distilled}

        new_query = evaluation.new_query
        if attempt < MAX_RETRIES and new_query:
            current_query = new_query  # 带条件的退避重试

    return {"content": "[缺失说明] 请 Writer 防御性描写..."}  # 兜底

# 并发执行
results = await asyncio.gather(*[_process_single_keypoint(item) for item in items])
```

**Researcher prompt 的半结构化标签蒸馏**（`agent_prompts.yaml` researcher 角色）：

Researcher 不仅评估检索质量，还负责将原始检索内容蒸馏为**半结构化标签**，供 Writer 精确解析：

```
对于 [Call] 类指令:            对于 [Concept] 类指令:      对于 [State] 类指令:
  <Signature>: 方法签名           <Definition>: 核心定义       <Enum_Values>: 合法状态值
  <Params>: 入参约束              <Behavior>: 运作行为        <Transition>: 状态变异条件
  <Throws>: 异常及触发条件
  <Returns>: 返回值结构
```

Writer prompt 的第 4 条红线 "无缝吞咽标签" 要求将这些标签转化为自然语言，禁止原样输出。

**Redis 语义缓存**（[rag_cache.py](file:///g:/Ai_Project/projectStudyHelper/ai-engine/app/utils/rag_cache.py)）：

- Key: `MD5("RAG_DOC:" + key_point)`，前缀 `rag_cache:`
- TTL: 604800 秒（7 天）
- 连接模式：短连接（`redis.from_url()` → `ping()` → `get/set` → `aclose()`）
- DB 隔离：DB=1，与 SSE Token 缓存（DB=0）隔离
- 降级：Redis 不可用时打印 debug 日志，不影响检索主流程

**为什么这样做**：

| 决策 | 原因 |
|------|------|
| 缓存前置 | 高频宏观概念（如 `[Concept] JWT 原理`）在第 2+N 个文件中命中缓存，LLM 调用降为 0 |
| 独立循环替代微批处理 | 从"统一轮次×批量"改为"每项独立"。缓存命中后该 key_point 直接跳过，不需等批次 |
| MAX_RETRIES=2 | 从配置的默认 3 次降为固定 2 次。经验数据：2 次重试后命中率提升到 90%+，第 3 次边际收益趋近于 0 |
| 防御性兜底 | 所有重试耗尽时写入标准化的缺失说明，Writer prompt 有对应的"防御性边界"规则处理 |
| asyncio.gather 并发 | 6 个 key_point 同时处理，总耗时 = 最慢那个的耗时，而非 6 倍串行 |

---

#### 2.3.2.3 Writer — 上下文隔离 + 源码锚定 + 调用树

**是什么**：Writer 是流水线的核心产出节点，融合 `Local_AST` + `External_Context` + `Critic_Feedback`，生成学术级 Markdown 解析文档。

**怎么做**：

Writer 采用 **XML 标签物理隔离** + **7 条绝对红线** + **调用树骨骼** 三重约束：

```yaml
# agent_prompts.yaml — Writer 核心结构
## 核心输入源与边界识别
1. <Local_AST>: 当前模块的真实代码结构
2. <External_Context>: 外部依赖半结构化标签（<Throws>, <Definition>）

## 7 条红线
1-5: 废话消除 / 隐藏第四面墙 / 禁止生活类比 / 无缝吞咽标签 / 防御性边界
6. 调用树优先（V6）：必须用 Markdown 缩进列表的调用树格式，
   绝对禁止使用 Mermaid 图表
7. 源码锚定法则：解释逻辑前必须先贴出 Local_AST 核心源码作为代码锚点
```

**V6 骨骼（调用树版）**：

```markdown
### {类名}.{方法名}
**定位**：(一句话架构生态位)
#### 契约 (Contract) — 输入/输出/副作用
#### 执行链路 (Flow)
- `{当前方法名}`
  - {步骤1}: {说明}
  - {步骤2}: {说明}
  - return {返回值}
#### 核心逻辑与意图 (What & Why)
1. **{步骤命名}**
   - **代码锚点**: `(...)`
   - **机制解析**: (...)
#### 边界与避坑 (Traps) — {条件} ➔ {后果}。{防御}
#### 导航 (Next)
```

> **历史版本**：V1-V4 使用四段 SOP 模板，V5 引入源码锚定法则 + What&Why 融合，**V6 将 Mermaid 图表替换为纯 Markdown 调用树**，彻底消除图表渲染依赖和右栏展示问题。

**为什么这样做**：

| 决策 | 原因 |
|------|------|
| V6 调用树替代 Mermaid | 450px 右栏无法舒适展示水平 sequenceDiagram；缩进列表天然适配窄栏，零渲染延迟 |
| 源码锚定法则 | Writer 此前脱离源码空谈架构，强制贴代码锚点后读者可对照验证 |
| XML 物理隔离 | 明确区分数据来源，防止把外部检索代码当成当前文件逻辑 |

---

#### 2.3.2.4 Critic — 格式检查器 (Format Validator) V6

**是什么**：Critic 是一个**结构化格式检查器**，按给定检查清单逐条核对文档。它不校验业务逻辑，不检查符号幻觉，不允许自创规则。经历了五代演化：

1. **V1-V3**：Prompt 检查清单 + CoT 记分卡 → 规则过拟合，误杀正常符号
2. **V4**：Blind Linter + Anti-PUA → 解决幻觉误杀和主观打回
3. **V5**：defects 数组 + Tolerance → LLM 仍自创规则（"括号不规范"——清单无此条目）
4. **V6（当前）**：**E0 精确匹配约束 + A5 What&Why 豁免 + 具体豁免列表** → 零误杀

**怎么做**：

**V6 核心原则**：

```yaml
【定位】结构化的格式检查器。目标：让合格文档快速通过。
E0. [精确匹配约束]：发现的问题必须精确对应 A1-D3 中的某条规则号。
    找不到匹配 → 必须 is_pass = true。严禁自创规则。
E1. [宽容度]：括号补充说明/简单文件段落偏短/同义词替换/一句话扩展为两句话 → PASS
E2. [骨架段落识别]：6 个锚点各有独立职责，What & Why 是独立段落，
    严禁要求合并到 Flow。
```

**V6 检查清单**：

| 编号 | 规则 | 类型 |
|------|------|------|
| A1 | 废话与补丁探测 | format |
| A2 | 标签遗留 | format |
| A3 | 调用树格式：缩进深度反映调用层级 | format |
| A4 | 骨架完整性（6 锚点齐全）| format |
| **A5** ★ | **What & Why 豁免：禁止要求改标题或合并到 Flow** | format |
| B1 | 输入/输出对账 | consistency |
| B2 | 角色天降 | consistency |
| C1 | 禁止文学修辞（工程术语合法） | tone |
| C2 | 隐藏第四面墙 | tone |
| C3 | 防主观推测 | tone |
| D1-D3 | 历史状态验收 + 死锁熔断 | stateful |

**V6 输出 Schema**：

```json
{
  "is_pass": boolean,
  "resolved_defects": ["已修复的规则编号"],
  "defects": [{
    "error_type": "format | consistency | tone | regression",
    "violated_rule": "A1-D3 中精确对应的规则编号",
    "evidence": "Writer 原话（限50字）",
    "analysis": "违规原因",
    "fix_action": "明确替换指令"
  }]
}
```

> **历史记录**：V5→V6 的核心改进是 **E0（精确匹配约束）**和 **A5（What & Why 豁免）**，根除了 Critic 自创规则打回的问题。

**为什么这样做**：

| 决策 | 原因 |
|------|------|
| E0 精确匹配约束 | 根除 LLM 自创规则。来自项目 32 的实际 bug：Critic 以"括号不规范"打回但清单无此条目 |
| A5 What&Why 豁免 | 防止 Critic 混淆 Flow 和 What&Why。来自项目 32 的 bug：Critic 要求"将 What&Why 改为 Flow" |
| 格式检查器定位 | V5 的"极其严苛的盲审"让 LLM 产生"我必须找 bug"的自我暗示，改为"格式检查器"后 PASS 率显著提升 |

---

#### 2.3.2.5 Extractor — Markdown → JavaCallbackPayload 结构映射

**是什么**：Extractor 是流水线的终端节点，将 Writer 产出的 Markdown 草稿映射为符合 Java 后端契约的 `JavaCallbackPayload` 结构化 JSON。

**怎么做**：

采用**两层降级策略**：

```python
# nodes.py — extraction_node 核心逻辑
try:
    # Layer 1: with_structured_output 强制结构化输出
    structured_llm = extractor_llm.with_structured_output(JavaCallbackPayload)
    payload = await structured_llm.ainvoke(messages)
    if isinstance(payload, JavaCallbackPayload):
        return {"final_payload": payload.model_dump()}
except Exception:
    # Layer 2: 手动 JSON 解析 + 字段归一化 + Pydantic 校验
    raw_text = await safe_invoke_llm(extractor_llm, messages)
    repaired = _repair_json(raw_text)           # 修复尾逗号/单引号等常见问题
    parsed = json.loads(repaired)
    parsed = _normalize_parsed_data(parsed, file_path)  # 字段名对齐 + 行号修复
    payload = JavaCallbackPayload.model_validate(parsed)
    return {"final_payload": payload.model_dump()}
```

**字段归一化（`_normalize_parsed_data`）**：

LLM 输出字段名不稳定（可能输出 `methodName` 或 `name` 而非 `chunkTitle`），通过字段映射表做防御性兼容：

```python
CHUNK_FIELD_MAP = {
    "methodName": "chunkTitle", "method_name": "chunkTitle",
    "name": "chunkTitle", "title": "chunkTitle",
    "desc": "explanation", "description": "explanation",
    "start_line": "startLine", "end_line": "endLine",
    # ... 共 20+ 映射
}
```

**为什么这样做**：

| 决策 | 原因 |
|------|------|
| with_structured_output 优先 | Pydantic 模型约束 LLM 输出格式，避免 JSON 解析错误。DashScope 兼容模式下部分模型不支持此特性，自动降级 |
| 字段映射表 | LLM 输出格式不稳定，同一概念可能用 4-5 种不同字段名。映射表确保 Java 端收到统一字段名 |
| 行号兜底 1 | 防止 LLM 输出 0 或负行号，数据库约束 `>= 1` |
| fail-fast | 两层均失败时抛出 `ValueError`，阻断流水线，防止脏数据落库 |

---

#### 2.3.3 语言无关的符号比对引擎设计

**是什么**：`_compute_hallucination_suspects` 是 Critic V3 的核心组件，将精确符号比对从 LLM 下沉到 Python 层。它是**语言无关**的——不依赖任何语言的保留字表，只依赖编程语言通用的命名约定。

**怎么做**：

引擎由六个独立可测试的函数组成：

```
_extract_draft_identifiers()
    │ 正则提取 PascalCase / camelCase / SCREAMING_SNAKE
    │ 过滤 Markdown 噪声词（Why/What/How/Entry/Call/Return...）
    ▼
_build_complete_valid_symbol_set()
    │ 从 AST 所有字段遍历提取（不截断）
    │ chunks.symbol_name / calls[] / parameters[] / class_name /
    │ return_type / classes[].fields[].name / imports[] / files[].functions[]
    ▼
差集运算 draft_ids - valid_set
    │
    ▼
7 层豁免规则逐层过滤（R1 → R7，优先级递减）
    │ 每层命中 → exempted++ → continue
    │ 7 层均不命中 → suspects.append()
    ▼
输出 (suspects, total_draft_symbols, exempted)
```

**提取规则详解**：

```python
def _extract_draft_identifiers(draft: str) -> set[str]:
    # PascalCase（ClassName）: 大写开头 + 至少一个小写字母
    # camelCase（variableName）: 小写开头 + 中间大写
    # SCREAMING_SNAKE（CONSTANT_VALUE）: 全大写 + 下划线
    # 噪声过滤: Why, What, How, Entry, Call, Pass, Fail...
```

**完整符号集构建**：

```python
def _build_complete_valid_symbol_set(ast_data: dict) -> set[str]:
    for chunk in ast_data.get("chunks", []):
        valid.add(symbol_name, class_name, return_type)
        for call in chunk.get("calls", []):
            valid.add(call)  # ← 这使 getUserId 进入合法集
        for param in chunk.get("parameters", []):
            valid.add(param_type, param_name)  # ← 这使 UserDTO 进入合法集
    for cls in ast_data.get("classes", []):
        for field in cls.get("fields", []):
            valid.add(field.name, field.type)  # ← 这使 accountBalance 进入合法集
```

**为什么这样做**：

| 决策 | 原因 |
|------|------|
| 语言无关设计 | 项目支持 Java/Python/Go/JS/TS/Rust 等多语言。不用任何语言保留字表，只依赖跨语言命名约定（驼峰/下划线） |
| 正则提取而非 AST 解析 | 草稿是 Markdown 文本，没有 AST。正则只需 O(N) 一次扫描，足够精确 |
| 7 层豁免而非 1 层 | 不同语言/场景需要不同豁免规则。R6（后缀命名）主要命中 Java/Spring 项目，但对 Go/Rust 零误伤；R7（上下文关键词）中英文通用 |
| 噪声词表持续扩展 | 实践发现 Mermaid 图关键词（Entry/Call/Pass/Fail）会被正则误捕。通过黑名单持续积累，不依赖语言特定的停用词表 |

---

#### 2.3.4 调试 Trace 机制（Local Debug Trace）

**是什么**：轻量级、无噪音的本地调试日志机制。在每个 LangGraph 节点执行后，对状态进行裁剪（剔除庞大的 `ast_data` 和 `global_context`），只保留该节点的核心产出物，写入独立 JSON 文件。

**怎么做**：

```python
# graph.py — run_agentic_analysis_async 中注入
debug_mode = ai_settings.debug_trace or settings.DEBUG
if debug_mode:
    trace_dir = f"storage/debug_traces/{project_id}_{datetime.now():%Y%m%d_%H%M%S}"

async for event in app.astream(initial_state):
    for node_name, node_state in event.items():
        # ...
        if debug_mode:
            pruned = _prune_state_for_debug(node_name, node_state)
            with open(f"{trace_dir}/{step:02d}_node_{node_name}.json", "w") as f:
                json.dump(pruned, f, indent=2)
```

**`_prune_state_for_debug` 裁剪规则**：

| 节点 | 保留字段 | 剔除字段 |
|------|----------|----------|
| `planner` | project_id, file_path, doc_plan | ast_data, global_context |
| `researcher` | project_id, file_path, retrieved_contexts | ast_data, global_context |
| `writer` | project_id, file_path, draft_content | ast_data, global_context |
| `critic` | project_id, file_path, qa_feedback, error_count | ast_data, global_context |
| `extractor` | project_id, file_path, final_payload | ast_data, global_context |

**启用方式**：

在 `ai-engine/.env` 中添加 `AI_DEBUG_TRACE=true`。Trace 文件输出到 `ai-engine/app/storage/debug_traces/`。

**为什么这样做**：

| 决策 | 原因 |
|------|------|
| 裁剪后落盘 | 原始 `ast_data` 可能包含数百个 chunk，一个 Trace 文件可达数 MB。裁剪后降至几百字节，可直接打开阅读 |
| 按节点分离 JSON | 非单一日志流（JSONL）。每节点独立文件，方便横向对比同一节点在不同轮次或不同文件中的表现 |
| 环境开关控制 | `AI_DEBUG_TRACE` 独立于 `DEBUG`，生产环境可单独开启 Trace 而不影响其他行为 |

---

#### 2.3.5 语义切片 → 向量数据库摄入全流程 (ChromaDB Ingestion)

**是什么**：从 Tree-sitter 解析源码生成 `ParsedProject`，到每条代码块的向量化持久化到 ChromaDB SQLite 数据库的完整五阶段流水线。

**怎么做**：

##### 阶段 1：语义切片（SemanticChunker）

**文件**：[chunker.py](file:///g:/Ai_Project/projectStudyHelper/ai-engine/app/utils/semantic_chunker/chunker.py)

```
项目源码目录
    │
    ▼  SemanticChunker.analyze_project(project_path)
    │
    ├── _discover_source_files() → 发现 .java/.py/.go/.js 等文件
    ├── Tree-sitter AST 解析 → 抽取类/方法/函数
    ├── _generate_chunks() → 生成标准化 CodeChunk 列表
    │
    └── 产出: ParsedProject
            .chunks = [CodeChunk × N]    ← 每个是完整的方法体/类骨架
            .edges  = [DependencyEdge]    ← 调用/继承/实现/包含关系
            .files  = [FileInfo]          ← 文件级元数据
```

此时 `parsed_project` 是纯 Python 内存对象，**尚未触及 ChromaDB**。

##### 阶段 2：注入 ToolContext（懒加载预备）

**文件**：[project_service.py](file:///g:/Ai_Project/projectStudyHelper/ai-engine/app/services/project_service.py#L604-L620)

```python
parsed_project = ParsedProject.model_validate(ast_data)
persist_dir = "storage/projects_chroma/{project_id}/"  # 每项目独立目录
init_tool_context(project_id, parsed_project,
                 chroma_persist_dir=persist_dir,
                 chunk_summaries=chunk_summaries)       # SAG 摘要映射表
```

`init_tool_context` 将 `parsed_project`（含所有 chunks）存到模块级 `_tool_ctx` 单例，设置 `_chroma_persist_dir` 存储路径，但 **不创建 ChromaDB 连接**（`_chroma_collection = None`）。

##### 阶段 3：首次检索时懒加载触发

**文件**：[tools.py](file:///g:/Ai_Project/projectStudyHelper/ai-engine/app/services/agent_v2/tools.py#L551-L579)

```python
def _get_chroma_collection(ctx):
    if ctx._chroma_collection is not None:
        return ctx._chroma_collection  # 已初始化，直接返回

    # ── 首次调用：创建/连接 ChromaDB ──
    client = chromadb.PersistentClient(path=persist_dir)
    collection_name = f"project_{project_id}_chunks"  # 例: "project_31_chunks"

    # 尝试连接已有 collection（断点续传场景）
    collection = client.get_or_create_collection(name=collection_name)

    # ⚠️ count==0 时才触发摄入（首次使用且无缓存数据）
    if collection.count() == 0:
        _ingest_chunks_to_chroma(parsed_project, collection)
```

**触发时机**：Researcher 第一次调用 `search_tech_docs(concept)` → `_search_project_chunks()` → `_get_chroma_collection()`。

**防重复机制**：`collection.count() == 0` 判定。已有数据时（断点续传/重试）直接复用。

##### 阶段 4：异步批量向量化

**文件**：[tools.py](file:///g:/Ai_Project/projectStudyHelper/ai-engine/app/services/agent_v2/tools.py#L597-L656)

核心流水线：

```
parsed_project.chunks (250 个 CodeChunk)
    │
    ├── 1. 预处理（纯 CPU，同步）
    │       for chunk in chunks:
    │           doc = _build_chunk_document(chunk, summary)
    │           # 拼接: context_header + SAG 摘要 + 源码
    │
    ├── 2. 切批: 250 → ceil(250/100) = 3 批
    │       batches = [texts[0:100], texts[100:200], texts[200:250]]
    │
    ├── 3. 并发 Embedding (asyncio.Semaphore(10))
    │       ┌───────────────────────────────────────────┐
    │       │ batch 0 ── _call_embedding_api ── vectors │  DashScope API
    │       │ batch 1 ── _call_embedding_api ── vectors │  text-embedding-v3
    │       │ batch 2 ── _call_embedding_api ── vectors │  1536 维
    │       └────────── 最多 10 并发 ────────────────────┘
    │              ↓
    │       asyncio.gather(*tasks, return_exceptions=True)
    │       失败批次 → 跳过，不阻塞其余
    │
    └── 4. 批量落库（1 次 collection.add）
            collection.add(
                ids=[...],        documents=[...],
                metadatas=[...],  embeddings=[[1536f], ...]
            )
```

**单条 document 的完整格式**：

```
// File: src/service/OrderService.java
// Symbol: createOrderAndDeduct (method)
// Lines: 23-49
// Language: java
[功能]: 扣减余额并生成全局唯一订单号 | [入参]: user:UserDTO, orderAmount:BigDecimal

@Transactional(rollbackFor = Exception.class)
public String createOrderAndDeduct(UserDTO user, BigDecimal orderAmount) {
    if (user.getAccountBalance().compareTo(orderAmount) < 0) { ... }
    BigDecimal newBalance = user.getAccountBalance().subtract(orderAmount);
    return "ORDER_" + UUID.randomUUID().toString();
}
```

其中 `[功能]: ...` 行是 SAG 摘要器生成的语义标签，拼接在源码头部后一起参与向量化。

##### 阶段 5：持久化到 SQLite

ChromaDB 底层是 SQLite3。`collection.add()` 写入后，数据落盘到：

```
storage/projects_chroma/{project_id}/
  └── chroma.sqlite3                    ← ChromaDB 内部 SQLite 文件
      ├── embeddings                     ← 向量数据块
      ├── embedding_metadata             ← 向量元数据
      ├── collections                    ← 集合配置
      └── ...
```

**Table 存储布局**（ChromaDB 内部结构）：

```
┌──────────────────────────────────────────────────────┐
│ ChromaDB document 存储格式                             │
├──────────┬───────────────────────────────────────────┤
│ id       │ "src/.../OrderService.java#createOrderAnd │
│          │   Deduct#23-49"                            │
├──────────┼───────────────────────────────────────────┤
│ document │ "// File: src/service/OrderService.java\n  │
│          │  // Symbol: createOrderAndDeduct (method)\n│
│          │  ... @Transactional ..."  ← 全文（含摘要）  │
├──────────┼───────────────────────────────────────────┤
│ metadata │ { file_path, symbol_name, node_type,       │
│          │   start_line, end_line, language,          │
│          │   class_name }                             │
├──────────┼───────────────────────────────────────────┤
│ embedding│ [0.023, -0.451, 0.891, ..., 0.332]        │
│          │ ← 1536 维 float32 向量                      │
└──────────┴───────────────────────────────────────────┘
```

**为什么这样做**：

| 决策 | 原因 |
|------|------|
| **懒加载** | `init_tool_context` 时只存数据，不创建连接。首次 `search_tech_docs()` 时才触发摄入。避免每个文件分析都重复初始化 |
| **collection 命名 `project_{id}_chunks`** | 每个项目独立隔离。ChromaDB 不支持跨 collection 查询，按项目 ID 隔离可避免串库且方便清理 |
| **持久化目录 `/storage/projects_chroma/{id}/`** | 与项目一对一绑定。删除项目时直接 `rm -rf` 对应目录，零残留 |
| **上下文头部 `// File: ...` 注释前置** | 防止向量检索"失忆"——语义匹配时可通过文件路径/类名/行号定位代码块来源 |
| **SAG 摘要前置拼接** | 摘要的语义特征参与向量化，让口语化查询（"怎么防止重复扣款"）通过语义匹配命中扣款逻辑代码 |
| **异步批量 Embedding API 调用** | 250 个 chunk → 3 批并发（Semaphore(10)），总耗时约 30s，vs 串行逐条 ~250s |
| **批量写而非逐条** | 1 次 `collection.add()` 事务比 250 次逐条 SQLite INSERT 快 30-50 倍 |
| **预计算 embeddings 传给 add()** | 避免 ChromaDB 内部逐条调用同步 Embedding API（不可控） |
| **单批失败不阻塞全量** | `asyncio.gather(return_exceptions=True)` + 过滤失败 chunk，确保 98% 的数据正常入库 |
| **config hash 迁移** | `_fts5_config_version` 表存储分词器哈希，检测到变更时自动 `DROP TABLE` 重建纯缓存表 |

---

#### 2.3.6 Prompt 设计演化史

Prompt 迭代是整个项目中变更最频繁、效果最显著的模块。以下是各版本的关键改进与触发原因：

```
V1（初始版）:
  Writer: "根据 AST 数据生成文档" — ❌ 暴露第四面墙
  Critic: "检查草稿是否准确" — ❌ 规则模糊，打回理由主观
  结果: Writer 输出 "AST 数据显示...", Critic 因各种主观理由反复 FAIL

V2（格式修复版）:
  Writer: 加入四段 SOP 模板 + 禁止生活类比
  Critic: 加入逐条检查清单 A/B/C/D/E
  结果: 格式达标，但 Critic 规则过拟合，误杀正常符号
  案例: setAccountBalance 被判为幻觉（不在 20 个截断符号中）

V3（CoT 记分卡版）:
  Critic: SymbolExemptionCheck 强制思维链
  + 豁免清单: Java 标准库、宏观架构、注释预留逻辑
  结果: LLM 仍然忽略豁免规则，继续按旧逻辑 FAIL

V4（Python 引擎版）:
  Python 层: _compute_hallucination_suspects 精确符号比对
  Critic: Anti-PUA 最高准则 + 渐进宽容
  Writer: 强制编号列表排版 + 显式禁止词表
  结果: userRepository 正确豁免，Critic 不再因内容不足 FAIL

V5（Blind Linter + 源码锚定版）:
  ★ Writer: 源码锚定法则 + What&Why 融合为三段式
  ★ Writer: XML 物理隔离（Local_AST / External_Context / Critic_Feedback）
  ★ Critic: Blind Linter + defects 数组 + evidence 精准替换锚点
  ★ Critic: A4 骨架完整性 + C3 防主观推测 + Tolerance 宽容度
  ★ Researcher: 半结构化标签蒸馏 + 独立检索循环 + Redis 语义缓存
  ★ Planner: 字段规范化契约（file_role + global_summary_focus 公式）

V6（格式检查器 + 调用树版 - 当前）:
  ★ Writer: 调用树替代 Mermaid（纯 Markdown 缩进列表，零图表依赖）
  ★ Critic: E0 精确匹配约束（找不到规则号就 PASS，严禁自创规则）
  ★ Critic: A5 What&Why 豁免（禁止要求合并到 Flow）
  ★ Critic: 从"极其严苛的盲审"重构为"结构化格式检查器"
  ★ Extractor: 1+N 拆分策略 + YAML 管理 prompt + 防篡改原则
  ★ Extractor: AST 数据注入修复（user_content 正确传递）
  ★ SAG 摘要器 + SQLite FTS5 精确路 + RRF 双路融合检索
  ★ LLM 级 Debug Trace（每次 LLM 调用的 prompt/response/Token 详情落盘）
  结果: 零误杀、零 Mermaid 依赖、窄栏完美适配、一次评审 PASS
```

**六大发现驱动的迭代**：

| 发现 | 触发条件 | 解决方案 |
|------|----------|----------|
| LLM 暴露元数据 | Trace 中发现 Writer 写 "AST 拓扑" | 显式禁止词表（V4） |
| Critic 机械符号匹配 | Critic 用 20 个截断符号判幻觉 | Python 层 7 层豁免（V4） |
| Critic 主观打回 | "B2 内容不足" 导致无限循环 | Anti-PUA + 渐进宽容（V4） |
| Writer 空谈脱离源码 | Writer 输出 "高效的订单处理" 无代码依据 | 源码锚定法则（V5） |
| Critic 自创规则 | 以"括号不规范"打回但 check list 无此条目 | **E0 精确匹配约束（V6）** |
| Mermaid 窄栏不可用 | 450px 右栏无法舒适展示水平时序图 | **调用树替代 Mermaid（V6）** |

Python 端 [JavaCallbackPayload](file:///g:/Ai_Project/projectStudyHelper/ai-engine/app/models/java_dto.py) 通过 HTTP POST 回调 Java 端 `/internal/api/projects/{projectId}/complete`：

```json
{
    "status": "success",
    "filePath": "src/main/java/com/example/controller/UserController.java",
    "errorMessage": null,
    "fileList": [
        {"filePath": "相对路径", "role": "controller", "importanceLevel": "高"}
    ],
    "chunkList": [
        {
            "filePath": "相对路径",
            "chunkTitle": "查询全部用户",
            "explanation": "调用 Service 层...",
            "startLine": 12,
            "endLine": 18,
            "beginnerTrap": "返回值是...",
            "isCoreLogic": true
        }
    ],
    "summaryList": [
        {
            "filePath": "相对路径",
            "moduleName": "UserController模块",
            "oneLineSummary": "提供 RESTful API",
            "lifeAnalogy": "就像餐厅的服务员"
        }
    ],
    "faqList": [
        {
            "filePath": "相对路径",
            "question": "有什么区别？",
            "answer": "所有方法返回值..."
        }
    ],
    "termList": [
        {
            "termKeyword": "AOP",
            "definition": "面向切面编程，不修改源码就能加功能"
        }
    ]
}
```

> **注意**：所有子模型（chunkList/summaryList/faqList/termList）均包含 `filePath` 字段，Java 端据此关联到 `project_file` 表的 `fileId`。

#### 核心工具模块

| 模块 | 路径 | 职责 |
|------|------|------|
| **LangGraph 多智能体** | `services/agent_v2/` | StateGraph 工作流组装、节点函数、状态管理 |
| **GraphRAG 工具** | `services/agent_v2/tools.py` | NetworkX 有向图依赖查询 + ChromaDB 向量检索 + 框架文档指引 + 扇出爆炸保护 |
| **语义切片器** | `utils/semantic_chunker/` | Tree-sitter AST 解析，多语言支持（Python/Java/JS-TS/Go），代码块提取与依赖图构建 |
| **一致性仲裁器** | `services/consistency_checker.py` | 跨文件术语一致性审查（MERGE/KEEP_SEPARATE/CONFLICT），LLM 批处理仲裁 |
| **服务编排** | `services/project_service.py` | 任务状态管理（TaskStore + 磁盘持久化）、多文件并发分析、Redis 缓存、Java 回调 |
| **Java DTO 模型** | `models/java_dto.py` | Python↔Java 数据契约定义（Pydantic 防腐层） |
| **提示词管理** | `core/prompt_manager.py` | YAML 提示词加载 + Few-shot 管理 + 热更新 |
| **智能问答** | `api/v1/endpoints/chat.py` | OpenAI Function Calling 流式问答（SSE），工具：`get_file_dependencies` |
| **云端 Embedding** | `tools/embeddings.py` | DashScope OpenAI 兼容接口文本向量化 |
| **SAG 摘要器** | `services/summarizer.py` | 小模型异步生成 `[功能] | [入参] | [外部调用]` 结构化摘要，Semaphore 并发控制 |
| **FTS5 精确检索引擎** | `utils/sqlite_search.py` | SQLite FTS5 全文索引，支持 `@Transactional`/`UserService.findAll` 等符号精确匹配，自动迁移 |
| **RAG 语义缓存** | `utils/rag_cache.py` | Redis 缓存 RAG 蒸馏结果（MD5 key），7 天 TTL，DB=1 隔离 |
| **JSON 清洗过滤器 (Java)** | `filter/JsonSanitizerFilter.java` | 剥离 LLM 可能残留的 Markdown 代码块外壳，防 Jackson 反序列化异常 |

#### 多文件并发分析

[project_service.py](file:///g:/Ai_Project/projectStudyHelper/ai-engine/app/services/project_service.py) 的 `_run_multi_file_analysis` 实现了：

1. 从 `ast_data` 提取全局上下文（edges、class_map、file_tree）
2. 按文件分组 chunks
3. 创建 WIP 临时目录存放单文件快照
4. 初始化 GraphRAG 工具上下文（`init_tool_context` → 构建 `nx.DiGraph` + ChromaDB 自动摄入）
5. `asyncio.Semaphore(max_concurrency=10)` 控制并发
6. 每个文件分析前检查快照（断点续传），分析成功后写入快照
7. 并发调用 LangGraph 流水线（`asyncio.gather`）
8. **跨文件一致性仲裁**：收集各文件 payload 后调用 `cross_file_consistency_check`，对 termList 中跨文件共享术语做 MERGE/KEEP_SEPARATE/CONFLICT 判定
9. 聚合所有快照，拼装最终 payload
10. 清理 GraphRAG 工具上下文
11. 一次性回调 Java 后端（成功后自动清理 WIP 目录）

#### 断点续传机制

```
storage/generated/{task_id}/
  └── task_info.json           # 任务状态持久化（磁盘+内存双写）

storage/wip_tasks/{project_id}/
  └── {file_path_hash}.json    # 单文件分析快照（断点续传）

storage/knowledge_snapshots/
  ├── fingerprint_source_{hash}.json   # 项目指纹（避免重复分析）
  └── snapshot_source_{hash}_{ts}.json # 处理快照（增量续传）
```

#### 智能问答（Chat Agent）

[chat.py](file:///g:/Ai_Project/projectStudyHelper/ai-engine/app/api/v1/endpoints/chat.py) 实现了基于 OpenAI API 的 Function Calling 问答：

- **工具**：`get_file_dependencies`（查询文件依赖图、类定义、方法签名和调用关系）
- **流式输出**：SSE 格式，事件类型包括 `message`（内容增量）、`tool_call`（工具调用）、`tool_result`（工具结果）、`error`、`done`、`usage`
- **多轮工具调用**：最多 5 轮 `max_tool_rounds`，防止无限循环
- **前置校验**：项目必须完成语义切片（`chunks.json` 存在）才能问答

## 3. 核心数据流

### 3.1 项目导入与解析流程

```
用户上传 ZIP / GitHub URL
    │
    ▼
Java 后端 ProjectController.importFromLocal() / importFromGitHub()
    ├── 保存 ZIP 到磁盘 / Git clone
    ├── 解压到 storage/projects/{id}/source/
    ├── 计算 fileHash (MD5 / Commit SHA)
    ├── 重复检测: findProjectByHash()
    │       ├── 重复 + action=new → 返回 isDuplicate=true
    │       ├── 重复 + action=force → 重置状态，强制重跑
    │       └── 重复 + action=resume → 断点续传
    ├── 创建 project 记录 (status=2)
    ├── 创建 ai_parse_task 记录
    ├── @Async triggerAiAnalysis()
    │       └── AiEngineClient.submitAnalyzeTask() → 调用 AI 引擎
    │               POST /api/v1/projects/analyze
    │               { project_path, project_id, action }
    │
    ▼
AI 引擎 project.py.analyze_project()
    ├── 创建 TaskInfo，返回 task_id
    └── 后台执行 run_v2_analysis()
            │
            ├── 自动调用 SemanticChunker 解析源码（_auto_parse_source）
            ├── 多文件并发分析（_run_multi_file_analysis）
            │       ├── 构建全局上下文（edges, class_map, file_tree）
            │       ├── ★ 初始化 GraphRAG 工具上下文（init_tool_context）
            │       ├── Semaphore 控制并发（max_concurrency=10）
            │       ├── 每文件: LangGraph 流水线 → WIP 快照
            │       └── ★ 跨文件一致性仲裁（cross_file_consistency_check）
            ├── 聚合所有文件结果
            ├── ★ 清理 GraphRAG 工具上下文
            └── 回调 Java 后端
                    POST /internal/api/projects/{id}/complete
                    { filePath, status, fileList, chunkList, summaryList, faqList, termList }
                    │
                    ▼
Java 后端 InternalProjectController.completeParse()
    ├── 更新 project.document_path
    ├── 更新 project.status = 3 (完成)
    ├── 保存 fileList → project_file 表
    ├── 保存 chunkList → file_chunk 表
    ├── 保存 summaryList → file_summary 表
    ├── 保存 faqList → file_faq 表
    └── 保存 termList → term_dictionary 表
```

### 3.2 SSE 进度推送流程

```
Vue ProgressView.vue
    │
    │  new EventSource('/api/v1/projects/{id}/progress/stream')
    ▼
Java ProjectController.streamProgress()
    ├── 创建 SseEmitter (180s 超时)
    ├── 注册 activeEmitters.put(projectId, emitter)
    ├── 启动心跳定时器 (15s): comment("keep-alive")
    └── 启动轮询定时器 (3s):
            │
            ▼
        projectService.queryProgress(projectId)
            ├── 查询 ai_parse_task 表获取 pythonTaskId
            ├── AiEngineClient.queryTaskProgress(pythonTaskId)
            │       GET /api/v1/projects/tasks/{pythonTaskId}
            │       <─── Python 返回 {status, progress, message, elapsed_seconds, ...}
            │
            └── emitter.send(event("progress").data(progress))
                    │
                    ▼
                Vue 接收 progress 事件 → 更新环形进度条 + 步骤条 + 日志
                    │
                    ▼
                终态 (SUCCESS/FAILED)
                    ├── emitter.complete() → 关闭 SSE 连接
                    └── 前端展示结果区域（进入学习舱 / 重试按钮）
```

### 3.3 三栏工作区数据流

```
用户进入 /workspace/{projectId}
    │
    ├── 加载术语词典: termStore.fetchTerms() → GET /api/v1/terms
    ├── 加载文件列表: getProjectFiles() → GET /api/v1/projects/{id}/files
    │       └── 数据库无记录时自动扫描源码目录（scanAndSaveSourceFiles）
    ├── 加载全局总览: getDocTree() + getDocContent() → GET /docs/tree + /docs/content
    │
    ▼
用户点击文件树节点
    │
    ├── activeView = 'FILE'
    ├── getFileDetail(filePath) → GET /api/v1/projects/{id}/files/detail?filePath=...
    │       返回: { filePath, fullSourceCode, summaryInfo, chunks[], faqs[] }
    │
    ├── 中栏: Monaco Editor 渲染源码（只读模式，自动检测语言）
    └── 右栏: 渲染 AI 解析面板
            ├── 概要卡片: moduleName + oneLineSummary + lifeAnalogy
            ├── 逻辑块列表: chunkTitle + explanation + beginnerTrap + isCoreLogic
            └── FAQ 折叠面板: question + answer

用户点击右栏逻辑块
    │
    ├── highlightLines(startLine, endLine) → Monaco 高亮目标行 + 暗化非目标行
    └── scrollToLine(startLine) → 滚动到目标行
```

### 3.4 智能问答数据流

```
用户在 ChatView 输入问题
    │
    │  POST /api/v1/projects/{id}/chat (fetch + ReadableStream)
    ▼
Java 后端代理 → Python AI 引擎
    │
    │  POST /api/v1/projects/{project_id}/chat
    ▼
Python chat.py
    ├── 前置校验: 项目必须完成语义切片
    ├── 构建 OpenAI Messages (system + history)
    ├── 工具定义: get_file_dependencies
    │
    ▼
LLM 流式响应 (SSE)
    ├── delta.content → 前端实时渲染 Markdown
    ├── tool_calls → 执行工具 → 返回 tool_result → 继续流式
    └── finish_reason=stop → event:done
```

## 4. 配置体系

### 4.1 前端配置

| 配置项 | 文件 | 说明 |
|--------|------|------|
| API baseURL | `vite.config.js` | 代理 `/api` → Java 后端 |
| 超时时间 | `api/project.js` | axios 30s 超时 |

### 4.2 Java 后端配置

| 配置项 | 值 | 说明 |
|--------|-----|------|
| 服务端口 | 8080 | `application.yml` |
| MySQL | localhost:3307/easy_read_db | `application.yml` |
| Redis | localhost:6379 | SSE Token 存储 |
| AI 引擎地址 | http://localhost:8001 | `ai.engine.base-url` |
| 项目存储 | ./storage/projects | `project.storage.base-path` |
| 文件大小限制 | 100MB | `spring.servlet.multipart` |

### 4.3 AI 引擎配置

| 配置项 | 环境变量 | 默认值 | 说明 |
|--------|----------|--------|------|
| LLM API Key | `LLM_API_KEY` | — | 通用 LLM 密钥 |
| LLM Base URL | `LLM_BASE_URL` | — | OpenAI 兼容接口地址 |
| LLM 默认模型 | `LLM_DEFAULT_MODEL` | — | 问答默认模型 |
| Planner 模型 | `AI_PLANNER_MODEL` | qwen3.5-plus-2026-04-20 | 文档规划 |
| Writer 模型 | `AI_WRITER_MODEL` | qwen3.5-plus-2026-04-20 | 文档撰写 |
| Critic 模型 | `AI_CRITIC_MODEL` | qwen-flash | 格式检查 |
| Extractor 模型 | `AI_EXTRACTOR_MODEL` | qwen3.5-plus-2026-04-20 | 结构化提取 |
| SAG 模型 | `AI_SAG_MODEL` | qwen-flash | 代码摘要生成 |
| 最大重试次数 | `AI_MAX_CRITIC_RETRY` | 2 | Writer↔Critic 循环上限 |
| Debug Trace | `AI_DEBUG_TRACE` | false | 节点+LLM 双级 Trace 落盘 |
| Java 回调地址 | `JAVA_BACKEND_URL` | — | 回调 Java 后端 URL |
| 文档输出目录 | `DOCGEN_OUTPUT_DIR` | — | 断点文件存储路径 |

## 5. 部署架构

```
┌─────────────────────────────────────────────────────────┐
│                    用户浏览器                             │
└─────────────┬───────────────────────────────────────────┘
              │
              ▼
┌─────────────────────────────────────────────────────────┐
│              Nginx 反向代理 (可选)                        │
│  /api/v1/*  →  Java:8080                                │
│  /          →  Vue 静态资源                               │
└─────────────┬───────────────────────────────────────────┘
              │
       ┌──────┴──────┐
       ▼             ▼
┌────────────┐ ┌────────────┐
│ Java:8080  │ │ Python:8001│
│ Spring Boot│ │ FastAPI    │
│            │ │            │
│ MySQL:3307 │ │ LLM API    │
│ Redis:6379 │ │ (DashScope)│
└────────────┘ └────────────┘
```

**启动顺序**：MySQL → Redis → Python AI Engine → Java Backend → Nginx/Vite

## 6. 关键设计决策

| 决策 | 原因 |
|------|------|
| Java SSE 代理而非前端直连 Python | 统一鉴权、避免暴露 Python 端口、支持心跳保活和轮询降级 |
| SseEmitter 180s 超时 + 15s 心跳 | 覆盖单文件 1~2 分钟解析耗时，防止 Nginx/浏览器因空闲断连 |
| 指数退避重连 + 轮询降级 | SSE 连接不稳定时的容错机制，最多 5 次重连后切换轮询 |
| **Pydantic 防腐层 (java_dto.py)** | 隔离 Python 内部数据结构与 Java 后端期望的 JSON 格式，字段归一化 |
| **Critic Best Effort 策略** | 达到最大重试次数强制放行，确保草稿数据不会凭空消失 |
| **WIP 快照断点续传** | 多文件分析中单文件失败不影响其他文件，支持增量重试 |
| **Semaphore 并发控制** | 防止触发大模型 API 的 429 限流报错（默认 max_concurrency=10） |
| **tenacity → 手写退避** | tenacity `@retry` 与结构化输出的降级逻辑存在致命冲突（成功结果被包装为 RetryError）。手写退避循环完全解耦 |
| **LangGraph astream 替代 invoke** | 实现节点级流式进度回调，每个节点完成后立即透传进度，前端进度条更平滑 |
| **确定性白盒路由替代 LLM 路由** | `_is_absolutely_simple_file` 只用客观字段做数学判定，可证明正确。LLM 做路由存在误判风险 |
| **符号比对下沉到 Python 层** | LLM 做精确字符串匹配不擅长且易误判。Python 差集运算 O(N) 100% 精确，7 层豁免规则可独立测试 |
| **Anti-PUA 评审界限** | Critic LLM 在无约束时倾向对简单代码提出不合理要求（"为什么不用分布式锁？"），导致 Writer 被迫编造内容。明确划定权限边界 |
| **上下文感知豁免 (R7)** | 纯结构规则无法处理 `userRepository`（注释预留符号）。上下文行检测"注释/预留/待实现"等关键词，精确豁免 |
| **渐进宽容 (N>=2 全面降级)** | 第二次重审时只查事实错误，防止 Critic 在每次 Writer 修改后提出新的主观要求形成无限循环 |
| **Writer 第四面墙隐藏** | LLM 倾向于暴露元数据（"AST 数据显示"），让读者产生疏离感。显式禁止词表 + 强制替换词表强制执行自然语言转化 |
| **学术化排版强制约束** | 测试表明列表结构比段落的理解速度提高约 40%。强制编号列表/项目符号解决"文字墙"问题 |
| **独立检索循环 + Redis 语义缓存 (Researcher V5)** | 每个 key_point 独立处理，asyncio.gather 并发；高频概念在第 2+N 个文件命中 Redis 缓存，LLM 调用降为 0 |
| **state 裁剪后 Trace 落盘** | 原始状态含 `ast_data`（数百 KB），直接落盘无法阅读。按节点保留核心字段（几百字节），可逐节点对比调试 |
| **Monaco Editor 只读模式** | 源码仅供阅读，配合逻辑块高亮实现双屏联动 |
| **术语悬浮提示 (Tippy.js)** | 降低初学者理解门槛，框架级专有名词自动标注白话释义 |
| **调用树替代 Mermaid（V6）** | 450px 右栏无法舒适展示水平 sequenceDiagram，缩进列表天然适配窄栏，零 JS 渲染依赖 |
| **E0 精确匹配约束（V6）** | Critic V5 仍存在自创规则误杀（如"括号不规范"），强制每个 fail 对应到具体规则号后，误杀率降至 0 |
| **SAG 摘要器 + FTS5 双路检索** | 向量语义 + 关键词精确互补，RRF 融合排序，召回率比纯 ChromaDB 提升约 40% |
| **LLM 级 Debug Trace** | 除节点级状态裁剪外，额外记录每次 LLM 调用的 prompt、response、token 详情，离线排查效率大幅提升 |
| **ChromDB 异步批量摄入** | 250 chunks × 串行 Embedding API ~250s → 3 批并发 (Semaphore 10) ~30s，约 8x 加速 |
| **Extractor 防篡改原则** | YAML 管理 prompt + 1+N 拆分策略 + user_content 正确传递 Writer 草稿，消除项目 34 的严重幻觉 |

## 7. 优化与性能提升

### 7.1 已实施的优化策略

#### 前端

| 优化项 | 实现方式 | 效果 |
|--------|----------|------|
| 路由级代码分割 | `router/index.js` 全部使用 `() => import(...)` 动态导入 | 首屏仅加载当前路由组件，减少初始包体积 |
| Monaco Editor 独立分包 | `vite.config.js` 配置 `manualChunks: { monaco: ['monaco-editor'] }` | Monaco 独立 chunk，不阻塞业务代码加载 |
| SSE 指数退避重连 | `ProgressView.vue` 实现 1s→2s→4s→8s→16s 退避 + 轮询降级 | 网络抖动时自动恢复，避免频繁重连雪崩 |
| SSE 心跳保活 | Java 端 15s 心跳 + 前端 EventSource 自动重连 | 防止 Nginx/浏览器因空闲断连 |

#### 后端

| 优化项 | 实现方式 | 效果 |
|--------|----------|------|
| 异步任务执行 | `@Async("asyncTaskExecutor")` 提交 AI 分析任务 | 接口立即返回，不阻塞 HTTP 线程 |
| 线程池隔离 | `AsyncConfig` 配置独立线程池（core=5, max=10, queue=50, CallerRunsPolicy） | AI 调度不占用 Tomcat 线程，队列满时降级为同步执行 |
| SSE 连接管理 | `ConcurrentHashMap<Long, SseEmitter>` + 新连接自动替换旧连接 | 防止内存泄漏，同一项目仅保持一个活跃连接 |
| SSE 终态自动清理 | 终态检测后 `emitter.complete()` + 取消定时任务 | 及时释放线程和连接资源 |
| 分页插件 | `MybatisPlusConfig` 注册 `PaginationInnerInterceptor` | 大数据量查询自动分页，避免全表扫描 |

#### AI 引擎

| 优化项 | 实现方式 | 效果 |
|--------|----------|------|
| **Planner 分流快速旁路** | `_is_absolutely_simple_file` 确定性分析 → 跳过 Researcher | 简单文件减少 ~20 次 LLM 调用/文件，质量零损失 |
| **Researcher 微批处理评估** | `_evaluate_retrieval_batch` 以 BATCH_SIZE=3 批量评估检索质量 | LLM 调用减少 ~62%（9 项 3 批 vs 9 项 9 次） |
| **GraphRAG 替换 Mock 工具** | NetworkX 有向图 + ChromaDB 向量检索 + 文本回退 + 框架指引 | Researcher 从返回 Mock 数据变为真实代码检索 |
| **跨文件一致性仲裁** | 多文件分析后调用 `cross_file_consistency_check` | termList 跨文件矛盾自动合并/纠正/保留 |
| **Semaphore 并发控制** | `_run_multi_file_analysis` 使用 `asyncio.Semaphore(10)` | 防止大模型 API 429 限流，控制同时处理的文件数 |

### 7.2 待实施的优化建议

#### 7.2.1 前端优化

##### A. Monaco Editor 懒加载

**现状**：[ProjectWorkspaceView.vue](file:///g:/Ai_Project/projectStudyHelper/frontend/src/views/ProjectWorkspaceView.vue#L201) 静态导入 `import * as monaco from 'monaco-editor'`，即使当前视图是"总览"模式也会加载 Monaco。

**优化方案**：

```javascript
// 改为动态导入
async function initMonaco() {
  const monaco = await import('monaco-editor')
  // ... 初始化逻辑
}
```

**预期收益**：工作区页面首次加载总览文档时减少 ~2MB 传输，切换到文件视图时按需加载。

##### B. 文件树虚拟滚动

**现状**：`el-tree` 直接渲染全部文件节点，大型项目（1000+ 文件）会导致 DOM 节点过多。

**优化方案**：引入 `el-tree-v2`（Element Plus 虚拟化树组件）或自行实现虚拟滚动。

```vue
<el-tree-v2
  :data="fileTreeData"
  :height="600"
  :props="{ label: 'label', children: 'children' }"
/>
```

**预期收益**：1000+ 文件项目文件树渲染时间从 ~500ms 降至 ~50ms，内存占用降低 80%。

##### C. 术语拦截性能优化

**现状**：[termStore.js](file:///g:/Ai_Project/projectStudyHelper/frontend/src/stores/termStore.js) 的 `interceptTerms()` 对每段文本执行正则全局替换，高频调用时（逻辑块列表渲染）存在性能瓶颈。

**优化方案**：

```javascript
// 1. 缓存已处理文本（LRU Cache）
const termCache = new Map()
const MAX_CACHE_SIZE = 500

function interceptTerms(html, forceRefresh = false) {
  if (!forceRefresh && termCache.has(html)) return termCache.get(html)
  const result = _doIntercept(html)
  if (termCache.size >= MAX_CACHE_SIZE) {
    const firstKey = termCache.keys().next().value
    termCache.delete(firstKey)
  }
  termCache.set(html, result)
  return result
}

// 2. 构建 Trie 树替代正则，O(M) 匹配（M=文本长度）
```

**预期收益**：术语替换耗时从 O(N×M) 降至 O(M)，重复文本直接命中缓存。

##### D. 组件级 Keep-Alive

**现状**：路由切换时组件完全销毁重建，工作区页面每次进入都重新加载文件列表和术语词典。

**优化方案**：

```vue
<!-- AppLayout.vue -->
<router-view v-slot="{ Component }">
  <keep-alive :include="['ProjectWorkspaceView']">
    <component :is="Component" />
  </keep-alive>
</router-view>
```

**预期收益**：从进度页返回工作区时无需重新请求 API，页面恢复延迟从 ~800ms 降至 ~50ms。

##### E. Markdown 渲染防抖

**现状**：[MarkdownRenderer.vue](file:///g:/Ai_Project/projectStudyHelper/frontend/src/components/MarkdownRenderer.vue) 的 `watch(content)` 立即触发重渲染，ChatView 流式输出时每收到一个 delta 就重渲染一次。

**优化方案**：

```javascript
import { debounce } from 'lodash-es' // 或自行实现

const debouncedRender = debounce(() => {
  renderedHtml.value = md.render(props.content)
  nextTick()
}, 80)

watch(() => props.content, debouncedRender, { immediate: true })
```

**预期收益**：流式输出场景下渲染频率从 ~60次/秒 降至 ~12次/秒，CPU 占用降低约 70%。

#### 7.2.2 后端优化

##### A. 批量插入替代逐条插入

**现状**：[ProjectServiceImpl.java](file:///g:/Ai_Project/projectStudyHelper/backend/easy_study_demo/src/main/java/com/example/easy_study_demo/service/impl/ProjectServiceImpl.java) 的 `completeParse()` 回调方法中，fileList/chunkList/summaryList/faqList/termList 全部逐条 `mapper.insert()`：

```java
// 当前实现（N 次 DB 交互）
for (CompleteRequestDTO.ChunkInfo chunk : chunks) {
    fileChunkMapper.insert(fileChunk);  // 每条一次 INSERT
}
```

**优化方案**：

```java
// MyBatis-Plus 批量插入（1 次 DB 交互）
List<FileChunk> batchList = chunks.stream()
    .map(this::toFileChunk)
    .collect(Collectors.toList());
fileChunkService.saveBatch(batchList, 500);  // 每批 500 条
```

**预期收益**：100 个文件 × 平均 5 个 chunk = 500 次 INSERT → 1 次 INSERT，回调落库时间从 ~3s 降至 ~100ms。

##### B. 数据库索引优化

**现状**：未发现显式索引定义，以下高频查询字段缺少索引：

| 表 | 字段 | 查询场景 | 预期收益 |
|----|------|----------|----------|
| `project_file` | `project_id` + `file_path` | 工作区文件详情查询 | 联合唯一索引，避免全表扫描 |
| `file_chunk` | `file_id` | 逻辑块列表加载 | 外键索引，JOIN 加速 |
| `file_summary` | `file_id` | 概要卡片加载 | 外键索引 |
| `file_faq` | `file_id` | FAQ 列表加载 | 外键索引 |
| `ai_parse_task` | `project_id` | 进度查询 | 避免全表扫描 |
| `project` | `file_hash` | 重复检测 | 唯一索引，MD5 查询 O(1) |

**优化方案**：

```sql
ALTER TABLE project_file ADD UNIQUE INDEX uk_project_filepath (project_id, file_path);
ALTER TABLE file_chunk ADD INDEX idx_file_id (file_id);
ALTER TABLE file_summary ADD INDEX idx_file_id (file_id);
ALTER TABLE file_faq ADD INDEX idx_file_id (file_id);
ALTER TABLE ai_parse_task ADD INDEX idx_project_id (project_id);
ALTER TABLE project ADD UNIQUE INDEX uk_file_hash (file_hash);
```

##### C. 接口级缓存

**现状**：无任何缓存层，术语词典、项目信息等低频变更数据每次请求都查库。

**优化方案**：

```java
// 1. Spring Cache + Redis 缓存术语词典
@Cacheable(value = "terms", key = "'all'")
public List<TermDictionary> listAll() {
    return termDictionaryMapper.selectList(null);
}

// 2. 项目信息缓存（5 分钟过期）
@Cacheable(value = "project", key = "#id", unless = "#result == null")
public Project getById(Serializable id) {
    return super.getById(id);
}

// 3. 文件列表缓存（项目完成后不变）
@Cacheable(value = "projectFiles", key = "#projectId")
public List<ProjectFile> listByProjectId(Long projectId) {
    return projectFileMapper.selectList(
        new LambdaQueryWrapper<ProjectFile>().eq(ProjectFile::getProjectId, projectId)
    );
}
```

**预期收益**：术语词典查询从 ~5ms/次 降至 ~0.5ms/次（Redis 命中），工作区页面加载减少 2~3 次 DB 查询。

##### D. SSE 进度推送优化

**现状**：3 秒轮询 Python 端查询进度，即使进度未变化也推送完整数据。

**优化方案**：

```java
// 1. 进度变化检测，未变化则跳过推送
String lastProgressKey = projectId + ":progress";
Integer lastProgress = progressCache.get(lastProgressKey);
if (lastProgress != null && lastProgress == currentProgress) {
    continue;  // 进度未变化，跳过本次推送
}
progressCache.put(lastProgressKey, currentProgress);

// 2. 动态轮询间隔：前期 5s（切片阶段慢），后期 2s（生成阶段快）
int interval = currentProgress < 20 ? 5000 : 2000;
```

**预期收益**：减少无效 SSE 事件推送约 40%，降低 Python 端查询压力。

##### E. RestTemplate → WebClient

**现状**：[AiEngineClient](file:///g:/Ai_Project/projectStudyHelper/backend/easy_study_demo/src/main/java/com/example/easy_study_demo/client/AiEngineClient.java) 使用同步 `RestTemplate` 调用 AI 引擎，每次查询进度占用一个 Tomcat 线程。

**优化方案**：

```java
// 改用 WebClient（非阻塞 I/O）
private final WebClient webClient = WebClient.builder()
    .baseUrl(baseUrl)
    .build();

public Mono<Map<String, Object>> queryTaskProgressAsync(String pythonTaskId) {
    return webClient.get()
        .uri("/api/v1/projects/tasks/" + pythonTaskId)
        .retrieve()
        .bodyToMono(String.class)
        .map(this::parseProgressResponse);
}
```

**预期收益**：SSE 轮询不再占用 Tomcat 线程，同等硬件下可支撑更多并发 SSE 连接。

#### 7.2.3 AI 引擎优化

##### A. LangGraph 流式进度回调

**现状**：`run_agentic_analysis_async` 仅在单文件分析完成后更新进度，多文件场景下进度更新粒度粗（每文件 1 次更新）。

**优化方案**：在 LangGraph 流水线各节点执行后回调进度：

```python
# graph.py 中添加节点级进度回调
async def run_agentic_analysis_async(..., on_progress=None):
    async for event in compiled_graph.astream(initial_state):
        node_name = list(event.keys())[0]
        progress_map = {
            "planner": 10, "researcher": 30,
            "writer": 60, "critic": 80, "extractor": 95,
        }
        if on_progress and node_name in progress_map:
            on_progress(progress_map[node_name], f"正在执行 {node_name}...")
```

**预期收益**：前端进度条更新更平滑，用户感知等待时间缩短。

##### B. LLM 响应缓存

**现状**：相同文件的重复分析（如 force 重跑）会重新调用 LLM，无缓存机制。

**优化方案**：

```python
import hashlib, json, os

def _cache_key(file_path: str, ast_hash: str) -> str:
    return hashlib.md5(f"{file_path}:{ast_hash}".encode()).hexdigest()

async def run_with_cache(file_path, ast_data, global_context, on_progress):
    ast_hash = hashlib.md5(json.dumps(ast_data, sort_keys=True).encode()).hexdigest()
    cache_path = f"storage/llm_cache/{_cache_key(file_path, ast_hash)}.json"
    
    if os.path.exists(cache_path):
        return json.loads(Path(cache_path).read_text(encoding="utf-8"))
    
    result = await run_agentic_analysis_async(...)
    
    os.makedirs(os.path.dirname(cache_path), exist_ok=True)
    Path(cache_path).write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    return result
```

**预期收益**：相同文件重复分析时直接命中缓存，耗时从 ~60s 降至 ~0.1s，节省 LLM Token。

##### C. Prompt Token 优化

**现状**：Writer 节点每次调用都传入完整 AST 数据和全局上下文，Token 消耗大。

**优化方案**：

```python
# 1. Planner 输出精简：只传递当前 target 相关的 AST 子集
def _extract_relevant_ast(ast_data, target_name):
    """只提取与当前 target 相关的 AST 子树"""
    chunks = ast_data.get("chunks", [])
    relevant = [c for c in chunks if c.get("symbol_name") == target_name
                or c.get("class_name") == target_name]
    return {"chunks": relevant, "project_path": ast_data.get("project_path")}

# 2. Global Context 按需裁剪：只传递当前文件的依赖子图
def _prune_global_context(global_context, file_path):
    edges = global_context.get("edges", [])
    relevant_edges = [e for e in edges
                      if file_path in e.get("source_id", "")
                      or file_path in e.get("target_id", "")]
    return {**global_context, "edges": relevant_edges}
```

**预期收益**：Writer 节点 Token 消耗降低约 40%~60%，API 调用成本下降。

##### D. SemanticChunker 多进程解析

**现状**：[chunker.py](file:///g:/Ai_Project/projectStudyHelper/ai-engine/app/utils/semantic_chunker/chunker.py) 支持 `ProcessPoolExecutor` 但默认 `max_workers=1`。

**优化方案**：

```python
# project_service.py 中调用时启用多进程
chunker = SemanticChunker(enable_graph=True, max_workers=os.cpu_count())
```

**预期收益**：大型项目（200+ 文件）源码解析时间从 ~30s 降至 ~8s（8 核 CPU）。

##### E. FastAPI Worker 多进程

**现状**：`uvicorn.run` 单进程运行，无法利用多核 CPU。

**优化方案**：

```bash
# 使用 gunicorn + uvicorn worker 多进程部署
gunicorn app.main:app \
  --workers 4 \
  --worker-class uvicorn.workers.UvicornWorker \
  --bind 0.0.0.0:8001 \
  --timeout 300
```

**预期收益**：4 Worker 可同时处理 4 个项目分析请求，吞吐量提升约 3.5 倍。

### 7.3 优化优先级矩阵

| 优先级 | 优化项 | 影响范围 | 实施难度 | 预期收益 | 状态 |
|--------|--------|----------|----------|----------|------|
| 🔴 P0 | 批量插入替代逐条插入 | 后端 | 低 | 回调落库 30x 加速 | ⏳ 待实施 |
| 🔴 P0 | 数据库索引优化 | 后端 | 低 | 查询 10x+ 加速 | ⏳ 待实施 |
| 🔴 P0 | GraphRAG 替换 Mock 工具 | AI 引擎 | 中 | Researcher 真实检索 | ✅ **已实施** |
| 🟡 P1 | Monaco Editor 懒加载 | 前端 | 低 | 首屏 -2MB | ⏳ 待实施 |
| 🟡 P1 | 接口级缓存 | 后端 | 中 | DB 查询减少 60% | ⏳ 待实施 |
| 🟡 P1 | Planner 分流快速旁路 | AI 引擎 | 低 | 简单文件 LLM 调用 -80% | ✅ **已实施** |
| 🟡 P1 | Researcher 独立检索循环 + Redis 缓存 | AI 引擎 | 中 | 高频概念 LLM 调用降为 0 | ✅ **已实施** |
| 🟡 P1 | Python 层幻觉预筛引擎 | AI 引擎 | 中 | Critic 误杀趋近于 0 | ✅ **已实施** |
| 🟡 P1 | Anti-PUA 评审边界 & 渐进宽容 | AI 引擎 | 低 | 消除主观打回循环 | ✅ **已实施** |
| 🟡 P1 | Writer 第四面墙 & 排版约束 | AI 引擎 | 低 | 文档可读性提升 | ✅ **已实施** |
| 🟡 P1 | 上下文感知符号豁免 R6+R7 | AI 引擎 | 低 | 注释预留符号不被误判 | ✅ **已实施** |
| 🟡 P1 | 节点级 Debug Trace 落盘 | AI 引擎 | 低 | 离线排查效率大幅提升 | ✅ **已实施** |
| 🟡 P1 | 跨文件一致性仲裁 | AI 引擎 | 中 | termList 全局一致 | ✅ **已实施** |
| 🟡 P1 | ChromaDB 异步批量向量化摄入 | AI 引擎 | 中 | 摄入效率 30-50x 提升 | ✅ **已实施** |
| 🟡 P1 | SAG 摘要器 + FTS5 双路检索 + RRF | AI 引擎 | 中 | 召回率 +40% | ✅ **已实施** |
| 🟡 P1 | Writer 调用树替代 Mermaid (V6) | AI 引擎 | 低 | 零图表依赖 | ✅ **已实施** |
| 🟡 P1 | Critic E0 精确匹配 + A5 豁免 (V6) | AI 引擎 | 低 | 误杀率降至 0 | ✅ **已实施** |
| 🟡 P1 | LLM 级 Debug Trace | AI 引擎 | 低 | 每次调用全记录 | ✅ **已实施** |
| 🟡 P1 | Extractor 防篡改 + YAML Prompt | AI 引擎 | 低 | 消除严重幻觉 | ✅ **已实施** |
| 🟡 P1 | RAG Redis 语义缓存 | AI 引擎 | 低 | 高频概念零 LLM | ✅ **已实施** |
| 🟡 P1 | Writer↔Critic 死锁熔断 | AI 引擎 | 低 | 规则冲突强制 PASS | ✅ **已实施** |
| 🟡 P1 | Java JSON 清洗 Filter | 后端 | 低 | 防 Markdown 外壳 | ✅ **已实施** |
| 🟢 P2 | 文件树虚拟滚动 | 前端 | 中 | 大项目渲染 10x 加速 | ⏳ 待实施 |
| 🟢 P2 | 术语拦截缓存 | 前端 | 低 | 术语替换 O(1) | ⏳ 待实施 |
| 🟢 P2 | SSE 进度变化检测 | 后端 | 低 | 无效推送 -40% | ⏳ 待实施 |
| 🟢 P2 | Prompt Token 裁剪 | AI 引擎 | 中 | Token 成本 -40% | ⏳ 待实施 |
| 🟢 P2 | SemanticChunker 多进程 | AI 引擎 | 低 | 解析 4x 加速 | ⏳ 待实施 |
| ⚪ P3 | 组件 Keep-Alive | 前端 | 低 | 页面恢复 -90% 延迟 | ⏳ 待实施 |
| ⚪ P3 | Markdown 渲染防抖 | 前端 | 低 | 流式 CPU -70% | ⏳ 待实施 |
| ⚪ P3 | RestTemplate → WebClient | 后端 | 高 | 并发连接数 5x | ⏳ 待实施 |
| ⚪ P3 | FastAPI 多 Worker | AI 引擎 | 低 | 吞吐量 3.5x | ⏳ 待实施 |
