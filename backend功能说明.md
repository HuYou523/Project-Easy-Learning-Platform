# Backend 功能说明文档

> 最后更新：2026-04-26

---

## 一、项目概述

Backend 是一个基于 Spring Boot 3.2 的 Java 后端服务，作为"源码学习平台"的核心枢纽，负责项目管理、AI 引擎对接、结构化数据存储、文档读取、用户学习进度跟踪等功能。

**技术栈：**
- 框架：Spring Boot 3.2.0 + Java 17
- ORM：MyBatis-Plus 3.5.5
- 数据库：MySQL 8.0
- 缓存：Redis
- API 文档：Knife4j / OpenAPI 3.0
- HTTP 客户端：RestTemplate
- 构建工具：Maven

---

## 二、核心功能模块

### 1. 项目管理模块（ProjectController + ProjectServiceImpl）

**文件位置：** `controller/ProjectController.java`、`service/impl/ProjectServiceImpl.java`

**功能描述：** 支持多渠道导入源码项目，管理项目生命周期。

**核心能力：**

| 能力 | 说明 |
|------|------|
| GitHub 导入 | 通过 Git 克隆远程仓库，支持指定分支 |
| ZIP 上传 | 接收用户上传的压缩包，自动解压 |
| 重复检测 | 基于 MD5（ZIP）或 Commit SHA（GitHub）判断是否已存在 |
| 执行模式控制 | 支持 new（全新）/ force（强制重跑）/ resume（断点续传） |
| 目录标准化 | 自动组织源码目录结构，生成 metadata.json |
| 异步 AI 分析 | 导入完成后自动异步调用 Python AI 引擎 |
| 项目列表 | 获取所有项目列表，按创建时间倒序 |
| 项目删除 | 删除项目及其关联的磁盘文件和数据库记录 |
| 临时文件清理 | ZIP 上传后自动清理临时压缩包 |

**存储结构：**
```
storage/projects/{projectId}/
├── source/          # 原始源码目录
└── parsed/          # AI 解析输出目录
    └── metadata.json
```

---

### 2. AI 引擎对接模块（AiEngineClient + ProjectTutorServiceImpl）

**文件位置：** `client/AiEngineClient.java`、`service/impl/ProjectTutorServiceImpl.java`

**功能描述：** 作为 Java 后端与 Python AI 引擎之间的桥梁，负责任务提交、进度查询和状态同步。

**核心能力：**

| 能力 | 说明 |
|------|------|
| 任务提交 | POST /api/v1/projects/analyze，支持 action 参数透传 |
| 进度查询 | GET /api/v1/projects/tasks/{pythonTaskId}，代理 Python 引擎进度 |
| 任务持久化 | 将 AI 任务记录写入 ai_parse_task 表 |
| 状态同步 | 将 Python 引擎的状态映射到本地数据库 |
| 异常处理 | 网络异常时返回降级状态，不影响主流程 |

**任务状态流转：**
```
PENDING → RUNNING → SUCCESS / FAILED
```

---

### 3. 回调处理模块（AiCallbackController + InternalProjectController）

**文件位置：** `controller/AiCallbackController.java`、`controller/InternalProjectController.java`

**功能描述：** 接收 Python AI 引擎的回调通知，更新任务状态并持久化分析结果。

**核心能力：**

| 能力 | 说明 |
|------|------|
| 新版回调 | POST /api/callback/ai/task-result，支持文件列表、代码块、概要、FAQ |
| 旧版回调 | POST /internal/api/projects/{projectId}/complete，仅更新状态和路径 |
| 状态更新 | 根据回调结果更新 ai_parse_task 表的状态和进度 |
| 数据落库 | 将文件列表、代码块、概要、FAQ 写入对应数据库表 |
| 错误记录 | 失败时记录 errorMessage 到数据库 |

**回调数据结构：**
```json
{
    "pythonTaskId": "5b0b6abb",
    "status": "success",
    "progress": 100,
    "filePath": "/app/storage/generated/5b0b6abb",
    "fileList": [
        {"filePath": "app.py", "role": "启动入口", "importanceLevel": "高"}
    ],
    "chunkList": [
        {"filePath": "app.py", "chunkTitle": "路由配置", "explanation": "...",
         "startLine": 10, "endLine": 25, "beginnerTrap": "...", "isCoreLogic": true}
    ],
    "summaryList": [
        {"filePath": "app.py", "moduleName": "主模块", "oneLineSummary": "...", "lifeAnalogy": "..."}
    ],
    "faqList": [
        {"filePath": "app.py", "question": "...", "answer": "..."}
    ]
}
```

---

### 4. 进度状态代理接口（ProjectController + ProjectServiceImpl）

**文件位置：** `controller/ProjectController.java`

**功能描述：** 为前端提供统一的进度查询接口，自动代理 Python 引擎的进度数据。

**核心能力：**

| 能力 | 说明 |
|------|------|
| 实时进度 | 查询 Python 引擎的实时进度百分比 |
| 阶段说明 | 返回当前处理阶段的文字描述 |
| 错误透传 | 将 Python 引擎的错误信息返回给前端 |
| 状态缓存 | 同时更新本地数据库的任务状态 |
| 降级处理 | Python 引擎不可用时返回本地缓存状态 |

**响应示例：**
```json
{
    "projectId": 19,
    "pythonTaskId": "abc12345",
    "status": "RUNNING",
    "progress": 45,
    "message": "正在分析代码块 12/30: UserService",
    "error": null,
    "outputDir": null,
    "elapsedSeconds": 23.5
}
```

---

### 5. 文档读取模块（ProjectDocController + ProjectDocServiceImpl）

**文件位置：** `controller/ProjectDocController.java`、`service/impl/ProjectDocServiceImpl.java`

**功能描述：** 读取 AI 引擎生成的 Markdown 学习文档，提供目录树和内容读取功能。

**核心能力：**

| 能力 | 说明 |
|------|------|
| 目录树构建 | 扫描固定文件 + 02_Modules/ 子目录，生成树形结构 |
| 内容读取 | 根据相对路径读取 Markdown 文档内容 |
| 路径解析 | 优先从 ai_parse_task.doc_result_path 获取，回退到默认 parsed/ 目录 |
| 路径安全 | normalize() + startsWith() 防止目录穿越攻击 |
| 双屏数据 | 返回源码 + 代码逻辑分块，支撑双屏联动阅读 |
| 源码读取 | 根据 fileId 读取项目源码文件内容 |

**文档目录结构：**
```
{task_id}/
├── 00_Project_Overview.md        # 项目全局导读
├── 01_Core_Architecture.md       # 核心架构与调用入口
├── 02_Modules/                   # 按源项目目录聚合的模块解析文档
└── 03_Critical_Flows.md          # 高价值业务流追踪
```

---

### 6. 沉浸式学习数据聚合模块（ProjectFileController + ProjectFileServiceImpl）

**文件位置：** `controller/ProjectFileController.java`、`service/impl/ProjectFileServiceImpl.java`

**功能描述：** 为前端双屏阅读器提供"原始代码"与"结构化解析语料"的聚合数据。

**核心能力：**

| 能力 | 说明 |
|------|------|
| 文件列表 | 获取项目源码文件列表，支持按重要性排序 |
| 自动扫描 | 数据库无记录时自动扫描源码目录并补录 |
| 角色猜测 | 根据文件名自动识别文件角色（入口/路由/服务等） |
| 重要性分级 | 根据路径特征自动判断文件重要性（高/中/低） |
| 数据聚合 | 同时返回原始源码 + 逻辑块 + 概要 + FAQ |
| 行号绑定 | 代码块与源码行号精准对齐，支撑前端高亮 |
| 磁盘回退 | 文件不存在时自动从磁盘扫描并创建数据库记录 |

**聚合响应结构：**
```json
{
    "filePath": "app.py",
    "fullSourceCode": "...",
    "summaryInfo": {
        "moduleName": "主模块",
        "oneLineSummary": "一句话概括",
        "lifeAnalogy": "生活类比"
    },
    "chunks": [
        {
            "id": 1,
            "chunkTitle": "路由配置",
            "explanation": "详细解释",
            "startLine": 10,
            "endLine": 25,
            "beginnerTrap": "初学者陷阱",
            "isCoreLogic": true
        }
    ],
    "faqs": [
        {"question": "问题", "answer": "解答"}
    ]
}
```

---

### 7. 术语词典模块（TermDictionaryController）

**文件位置：** `controller/TermDictionaryController.java`

**功能描述：** 提供全局术语词典，供沉浸式阅读器的 Tooltip 悬浮提示使用。

**核心能力：**

| 能力 | 说明 |
|------|------|
| 术语查询 | 返回所有术语及其白话文解释 |
| 排序输出 | 按 ID 升序返回，保证前端展示一致性 |

---

### 8. SSE 直连支持

**文件位置：** `service/impl/ProjectServiceImpl.java`

**功能描述：** 为前端生成访问 Python 引擎的临时 Token，支持 SSE 实时推送。

**核心能力：**

| 能力 | 说明 |
|------|------|
| Token 生成 | 为每个项目生成唯一的 SSE 连接 Token |
| Redis 存储 | Token 存入 Redis，设置 300 秒过期时间 |
| 连接地址 | 返回完整的 SSE 连接地址供前端使用 |

---

### 9. 异常处理模块（GlobalExceptionHandler）

**文件位置：** `common/exception/GlobalExceptionHandler.java`

**功能描述：** 统一异常处理，将各类异常转换为标准的 Result<T> 响应格式。

**核心能力：**

| 异常类型 | 说明 |
|----------|------|
| AiServiceException | AI 服务调用异常 |
| BusinessException | 业务逻辑异常 |
| ValidationException | 参数校验异常 |
| 全局捕获 | 兜底捕获所有未处理异常 |

---

## 三、数据模型

### 实体清单

| 实体 | 表名 | 说明 |
|------|------|------|
| Project | project | 项目基本信息表 |
| AiParseTask | ai_parse_task | AI 解析任务表 |
| ProjectFile | project_file | 项目文件列表表 |
| FileChunk | file_chunk | 代码逻辑分块表 |
| FileSummary | file_summary | 文件概要信息表 |
| FileFaq | file_faq | 文件 FAQ 表 |
| TermDictionary | term_dictionary | 术语词典表 |
| UserProgress | user_progress | 用户学习进度表 |

### Project（项目表）

```java
{
    id: Long,                    // 项目 ID
    sourceType: String,          // 来源类型（github/local）
    sourcePath: String,          // 源码路径
    projectName: String,         // 项目名称
    githubUrl: String,           // GitHub 仓库地址
    fileHash: String,            // 文件指纹（MD5 或 Commit SHA）
    coreComponents: String,      // AI 提取的核心组件数组
    summary: String,             // 项目白话文简介
    status: Byte,                // 状态机：0-排队中, 1-拉取中, 2-AI解析中, 3-完成, 4-失败
    isStandard: Boolean,         // 是否为标准结构
    documentPath: String,        // AI 生成的 Markdown 文档路径
    createdAt: LocalDateTime,
    updatedAt: LocalDateTime
}
```

### AiParseTask（AI 解析任务表）

```java
{
    id: Long,                    // 任务 ID
    userId: Long,                // 关联项目 ID
    repoUrl: String,             // 项目地址
    pythonTaskId: String,        // Python 引擎任务 UUID
    status: String,              // PENDING/RUNNING/SUCCESS/FAILED
    progress: Integer,           // 进度 0-100
    errorMessage: String,        // 错误信息
    docResultPath: String,       // 文档结果路径
    createTime: LocalDateTime,
    updateTime: LocalDateTime
}
```

### FileChunk（代码逻辑分块表）

```java
{
    id: Long,                    // 分块 ID
    fileId: Long,                // 关联文件 ID
    chunkTitle: String,          // 逻辑块标题
    explanation: String,         // 通俗易懂的大白话解释
    startLine: Integer,          // 源码起始行号（1-based）
    endLine: Integer,            // 源码结束行号（1-based）
    beginnerTrap: String,        // 初学者易踩坑点
    isCoreLogic: Boolean,        // 是否为核心业务逻辑
    createdAt: LocalDateTime
}
```

### FileSummary（文件概要表）

```java
{
    id: Long,                    // 概要 ID
    fileId: Long,                // 关联文件 ID
    moduleName: String,          // 模块名称
    oneLineSummary: String,      // 一句话概括
    lifeAnalogy: String          // 生活类比
}
```

### FileFaq（文件 FAQ 表）

```java
{
    id: Long,                    // FAQ ID
    fileId: Long,                // 关联文件 ID
    question: String,            // 问题
    answer: String               // 解答
}
```

### ProjectFile（项目文件表）

```java
{
    id: Long,                    // 文件 ID
    projectId: Long,             // 关联项目 ID
    filePath: String,            // 文件相对路径
    role: String,                // 文件角色描述
    importanceLevel: String,     // 重要性等级：高/中/低
    createdAt: LocalDateTime
}
```

---

## 四、API 接口

### 项目管理接口

| 接口 | 方法 | 说明 |
|------|------|------|
| `/api/v1/projects/import/github` | POST | GitHub 项目导入（支持 action 参数） |
| `/api/v1/projects/import/local` | POST | 本地 ZIP 上传（支持 action 参数） |
| `/api/v1/projects/tasks/{projectId}/progress` | GET | 查询解析进度（代理 Python 引擎） |
| `/api/v1/projects/{projectId}/generate-token` | POST | 生成 SSE Token |
| `/api/v1/projects/list` | GET | 获取项目列表 |
| `/api/v1/projects/{projectId}` | DELETE | 删除项目 |

### 文档读取接口

| 接口 | 方法 | 说明 |
|------|------|------|
| `/api/v1/projects/{projectId}/docs/tree` | GET | 获取文档目录树 |
| `/api/v1/projects/{projectId}/docs/content` | GET | 读取文档内容 |
| `/api/v1/projects/{projectId}/docs/files/{fileId}/dual-pane` | GET | 获取双屏联动数据 |
| `/api/v1/projects/{projectId}/docs/files/{fileId}/source` | GET | 读取源码文件 |

### 文件详情接口

| 接口 | 方法 | 说明 |
|------|------|------|
| `/api/v1/projects/{projectId}/files` | GET | 获取项目文件列表 |
| `/api/v1/projects/{projectId}/files/detail` | GET | 获取文件详情（沉浸式学习数据聚合） |

### 术语词典接口

| 接口 | 方法 | 说明 |
|------|------|------|
| `/api/v1/terms` | GET | 获取全部术语词典 |

### 回调接口

| 接口 | 方法 | 说明 |
|------|------|------|
| `/api/callback/ai/task-result` | POST | AI 任务结果回调（新版） |
| `/internal/api/projects/{projectId}/complete` | POST | 解析完成回调（旧版） |

---

## 五、配置说明

**配置文件：** `application.yml`

### 存储配置

| 配置项 | 说明 | 示例值 |
|--------|------|--------|
| project.storage.base-path | 基础存储路径 | ./storage |
| project.storage.max-size-mb | 上传文件大小限制（MB） | 100 |

### AI 引擎配置

| 配置项 | 说明 | 示例值 |
|--------|------|--------|
| ai.engine.base-url | Python AI 引擎地址 | http://localhost:8001 |

### 数据库配置

| 配置项 | 说明 | 示例值 |
|--------|------|--------|
| spring.datasource.url | MySQL 连接地址 | jdbc:mysql://localhost:3306/easy_read_db |
| spring.datasource.username | 数据库用户名 | root |
| spring.datasource.password | 数据库密码 | 123456 |

### Redis 配置

| 配置项 | 说明 | 示例值 |
|--------|------|--------|
| spring.data.redis.host | Redis 主机地址 | localhost |
| spring.data.redis.port | Redis 端口 | 6379 |

---

## 六、启动方式

```bash
# 进入后端目录
cd g:\Ai_Project\projectStudyHelper\backend\easy_study_demo

# 编译项目
mvn clean compile

# 运行项目
mvn spring-boot:run
```

启动后访问 `http://localhost:8080/doc.html` 可查看 Knife4j API 文档。

---

## 七、已实现功能清单

| 功能模块 | 状态 | 说明 |
|----------|------|------|
| GitHub 项目导入 | ✅ 已完成 | 支持指定分支 |
| ZIP 上传导入 | ✅ 已完成 | 自动解压和目录标准化 |
| 重复检测 | ✅ 已完成 | 基于 MD5/Commit SHA |
| 执行模式控制 | ✅ 已完成 | new / force / resume |
| AI 引擎对接 | ✅ 已完成 | 任务提交 + 进度查询 |
| 回调处理 | ✅ 已完成 | 新版 + 旧版双回调接口 |
| 进度代理 | ✅ 已完成 | 实时进度 + 阶段说明 |
| 文档目录树 | ✅ 已完成 | 固定文件 + 模块目录 |
| 文档内容读取 | ✅ 已完成 | 路径安全校验 |
| 双屏联动数据 | ✅ 已完成 | 源码 + 逻辑分块 |
| 文件列表自动扫描 | ✅ 已完成 | 磁盘回退 + 角色猜测 |
| 沉浸式数据聚合 | ✅ 已完成 | 源码 + 逻辑块 + 概要 + FAQ |
| 术语词典 | ✅ 已完成 | 全局术语查询 |
| SSE Token 生成 | ✅ 已完成 | Redis 缓存 + 过期时间 |
| 项目列表 | ✅ 已完成 | 按创建时间倒序 |
| 项目删除 | ✅ 已完成 | 清理磁盘 + 数据库记录 |
| 异常处理 | ✅ 已完成 | 统一 Result<T> 封装 |
| Knife4j 文档 | ✅ 已完成 | /doc.html 路径访问 |

---

## 八、待实现功能

| 功能模块 | 状态 | 说明 |
|----------|------|------|
| 用户认证 | 🚧 规划中 | JWT Token 认证 + 权限控制 |
| 学习进度跟踪 | 🚧 规划中 | 记录用户阅读进度和打卡 |
| 游戏化反馈 | 🚧 规划中 | 积分、徽章、排行榜 |
| 评论互动 | 🚧 规划中 | 代码块级别的评论和问答 |
| 分享功能 | 🚧 规划中 | 生成分享链接和二维码 |

---

## 九、项目路径

**根目录：** `g:\Ai_Project\projectStudyHelper\backend\easy_study_demo`

**核心目录结构：**
```
src/main/java/com/example/easy_study_demo/
├── client/              # AI 引擎客户端
├── common/              # 通用组件（Result、异常处理）
├── config/              # 配置类
├── controller/          # 控制器
├── dto/                 # 数据传输对象
│   ├── ai/              # AI 引擎相关 DTO
│   ├── request/         # 请求 DTO
│   └── response/        # 响应 DTO
├── entity/              # 实体类
├── mapper/              # MyBatis-Plus Mapper
├── service/             # 服务接口
│   └── impl/            # 服务实现
└── utils/               # 工具类
```
