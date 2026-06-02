# AI Engine 全链路测试套件说明

## 目录结构

```
tests/
├── scripts/                      # 测试脚本目录
│   ├── conftest.py              # 共享 Fixtures 和 Mock 数据
│   ├── test_parsing_logic.py    # A. 静态解析验证
│   ├── test_enrichment_pipeline.py  # B. 语义增强引擎验证
│   ├── test_vector_storage.py   # C. 向量存储与隔离验证
│   ├── test_knowledge_engine.py # D. 知识提取引擎验证
│   ├── test_semantic_chunker.py # E. 语义分块器验证
│   ├── test_full_pipeline.py    # F. 全链路集成测试（E2E）
│   └── __init__.py              # Python 包标识
├── results/                      # 测试结果输出目录
│   ├── test_results.txt         # pytest 原始输出日志
│   ├── test_report.txt          # 中文详细测试报告
│   └── analysis_output/         # 分析输出文件
│       ├── chunks.json          # 分块数据
│       ├── adjacency.json       # 邻接表
│       ├── dependency_graph.json  # 依赖图 JSON
│       ├── dependency_graph.dot   # 依赖图 DOT 格式
│       └── dependency_graph.mmd   # 依赖图 Mermaid 格式
└── TEST_GUIDE.md                # 本文档
```

---

## 测试概览

| 测试文件 | 功能模块 | 测试数量 | 说明 |
|---------|---------|---------|------|
| `test_parsing_logic.py` | 静态解析验证 | 17 | 拓扑排序、PageRank、综合评分、真实项目解析 |
| `test_enrichment_pipeline.py` | 语义增强引擎验证 | 14 | 下游摘要传递、LLM 响应解析、断点续传 |
| `test_vector_storage.py` | 向量存储与隔离验证 | 25 | 元数据扁平化、重排逻辑、多租户隔离 |

**总计：56 个测试用例，全部通过（4.29s）**

---

## 一、test_parsing_logic.py — A. 静态解析验证

### 功能说明

测试 `SemanticChunker` 的图论算法和打分系统，包括：

1. **拓扑排序** — 正常依赖链的执行顺序
2. **循环依赖处理** — Tarjan SCC 检测与拆解（A→B→C→A）
3. **叶子/根节点识别** — 无依赖节点优先处理
4. **空项目安全处理** — 边界条件覆盖
5. **PageRank 计算** — 被高度依赖的节点获得更高分数
6. **归一化算法** — 分数映射到 [0, 1] 区间
7. **多维加权打分** — `S_final = w_static * PR + w_llm * Score_llm`
8. **重要性分级** — critical / important / normal 三级划分
9. **NetworkX 图构建** — 依赖图 ↔ NetworkX 双向转换
10. **真实项目端到端** — 基于 Project 19 解析并计算 PageRank

### 测试类结构

```
TestTopologicalSort     (5 tests)  — 拓扑排序正确性
TestPageRank            (6 tests)  — PageRank 算法验证
TestFinalScores         (4 tests)  — 综合评分公式验证
TestRealProjectParsing  (2 tests)  — 真实项目解析验证
```

### 使用方法

```bash
cd g:\Ai_Project\projectStudyHelper\ai-engine
python -m pytest tests/scripts/test_parsing_logic.py -v
```

---

## 二、test_enrichment_pipeline.py — B. 语义增强引擎验证

### 功能说明

测试 `KnowledgeExtractionEngine` 的 LLM 集成和数据流，包括：

1. **自下而上摘要传递** — 下游函数摘要正确注入上层 Prompt
2. **无下游占位符** — 叶子节点的 Prompt 处理
3. **未摘要下游降级** — 下游未完成时显示占位信息
4. **Prompt 模板渲染** — 变量替换完整性验证
5. **LLM JSON 响应解析** — 标准 JSON / 代码块包裹 / 无效 JSON / 缺失字段
6. **快照保存与加载** — JSON 序列化/反序列化
7. **快照应用到项目** — 已处理节点跳过
8. **无快照回退** — 无 snapshot 文件时返回空 ID 列表
9. **引擎完整流程（LLM 禁用）** — 纯静态打分 + metadata 写入
10. **引擎 Pagerank 一致性** — 引擎输出 vs 直接调用 compute_final_scores
11. **Mock LLM 完整流程** — 模拟 LLM 调用的端到端测试
12. **LLM 错误降级** — 超时 → 无效 JSON → 恢复正常
13. **断点续传验证** — 中断后从 snapshot 恢复，跳过已处理节点

### Mock 策略

```python
# LLM 调用 Mock — 模拟 AsyncOpenAI.chat.completions.create
with patch("app.utils.knowledge_engine.summarizer.AsyncOpenAI"):
    # 返回: {"score": 7, "summary": "...", "concepts": [...]}
    # 或: TimeoutError / 无效JSON字符串
```

### 测试类结构

```
TestDownstreamContext   (4 tests)  — 下游依赖上下文构建
TestLLMResponseParsing  (4 tests)  — LLM 响应解析鲁棒性
TestSnapshotResume      (3 tests)  — 快照断点续传机制
TestEngineNoLLM         (2 tests)  — 引擎无 LLM 模式
TestEngineWithMockLLM   (3 tests)  — 引擎 Mock LLM 模式
```

### 使用方法

```bash
cd g:\Ai_Project\projectStudyHelper\ai-engine
python -m pytest tests/scripts/test_enrichment_pipeline.py -v
```

---

## 三、test_vector_storage.py — C. 向量存储与隔离验证

### 功能说明

测试 `VectorStorageEngine` 和相关模块，包括：

#### 纯逻辑测试（无需 ChromaDB）

1. **元数据扁平化 — List 转换**：`["Redis", "缓存"]` → `"Redis, 缓存"`
2. **元数据扁平化 — Dict 转换**：`{"host": "localhost"}` → JSON 字符串
3. **元数据扁平化 — 基本类型保留**：int/float/bool/str 不变
4. **元数据扁平化 — None 移除**
5. **元数据扁平化 — 空 List/Dict 处理**
6. **元数据扁平化 — Roundtrip 还原**：扁平化后可 split/json.loads 还原
7. **复合文本构建**：摘要 + 核心概念 + 源码拼接格式
8. **搜索重排 — 高 semantic_score 排首位**：自定义权重 w_imp=0.8 时重要性优先
9. **搜索重排 — 默认权重高相似度优先**：w_sim=0.6 时向量相似度主导
10. **搜索重排 — 边界条件**：空列表 / 单项 / 等分

#### 集成测试（Mock ChromaDB Collection）

> 由于 ChromaDB 1.5.x Rust 后端在 Windows 上存在 access violation 问题，
> 集成测试通过 mock Collection 对象来验证引擎业务逻辑。

11. **基本 Upsert 与 Search 流程**：写入成功、调用 collection.upsert
12. **多租户隔离**：Project_A 搜索结果不含 Project_B 数据
13. **删除项目数据**：按 project_id 清空，数量一致
14. **跳过未处理 Chunk**：`processed=False` 的 Chunk 不入库
15. **元数据扁平化在 Upsert 中生效**：List/Dict 存入前已转为字符串
16. **搜索结果结构验证**：返回 SearchResult / SearchResultItem 正确类型
17. **搜索结果重排降序**：rerank_score 从大到小排列
18. **project_id 元数据绑定**：upsert 时自动注入 project_id 字段

### Mock 策略

```python
# Embedding 调用 Mock — 根据输入数量动态返回对应数量的 1024 维向量
async def _mock_embedding_create(**kwargs):
    count = len(kwargs.get("input", []))
    return MagicMock(data=[MagicMock(embedding=[0.1]*1024) for _ in range(count)])

# ChromaDB Collection Mock — 验证 upsert/query/delete 参数正确性
mock_collection.upsert = MagicMock()
mock_collection.query = MagicMock(return_value={...})
mock_collection.get = MagicMock(return_value={...})
```

### 测试类结构

```
TestMetadataFlatten          (7 tests)  — 元数据扁平化纯逻辑
TestBuildPageContent         (3 tests)  — 复合文本构建
TestReranker                 (5 tests)  — 搜索结果重排算法
TestVectorStorageEngineMocked(8 tests)  — 引擎集成测试（Mock ChromaDB）
```

### 使用方法

```bash
cd g:\Ai_Project\projectStudyHelper\ai-engine
python -m pytest tests/scripts/test_vector_storage.py -v
```

---

## 四、conftest.py — 共享 Fixtures

### 提供的 Mock 数据

| Fixture 名称 | 类型 | 用途 |
|-------------|------|------|
| `mock_parsed_project` | ParsedProject | 5 个文件的标准模拟项目 |
| `mock_cyclic_project` | ParsedProject | 含 A→B→C→A 循环的项目 |
| `mock_enriched_project` | ParsedProject | 含 processed/summary/metadata 的项目 |
| `temp_chroma_dir` | str (临时目录) | ChromaDB 临时路径 |
| `temp_snapshot_dir` | str (临时目录) | 快照文件临时路径 |
| `mock_llm_client` | AsyncOpenAI Mock | 成功响应的 LLM Mock |
| `mock_llm_client_with_errors` | AsyncOpenAI Mock | 超时+错误JSON的 LLM Mock |
| `mock_embedding_client` | AsyncOpenAI Mock | 动态返回向量的 Embedding Mock |

### Mock 项目结构（mock_parsed_project）

```
src/app.py          → app_main (FUNCTION)    ← 依赖 path_tool.resolve_path
src/path_tool.py    → resolve_path (FUNCTION) ← 工具函数，被高度依赖
src/data_service.py → DataService (CLASS)    ← 依赖 resolve_path
src/api_routes.py   → create_router (FUNC)   ← 依赖 app_main, DataService
tests/test_helper.py → TestHelpers (CLASS)   ← 孤立模块，无依赖
```

---

## 六、全链路集成测试 — F. E2E 端到端验证

### 功能说明

测试从"源码指定"到"Markdown 文档产出"的完整流水线，验证 API 接口层和后台服务层的协同工作。

### 测试流程

1. **启动服务** — 确保 FastAPI 服务运行在 `http://localhost:8000`
2. **提交任务** — 向 `POST /api/v1/analyze` 发送请求，指定测试项目路径
3. **轮询进度** — 循环调用 `GET /api/v1/tasks/{task_id}` 直到任务完成
4. **获取结果** — 调用 `GET /api/v1/docs/{task_id}` 获取生成的文档列表
5. **内容验证** — 检查核心文档是否存在、内容非空、包含小贴士引用块

### 核心接口

| 接口 | 方法 | 说明 |
|------|------|------|
| `/api/v1/analyze` | POST | 启动分析任务，返回 task_id |
| `/api/v1/tasks/{task_id}` | GET | 查询任务进度（阶段、百分比） |
| `/api/v1/docs/{task_id}` | GET | 获取生成的文档文件树 |

### 请求/响应示例

```bash
# 1. 提交分析任务
curl -X POST http://localhost:8000/api/v1/analyze \
  -H "Content-Type: application/json" \
  -d '{"project_name": "my-project", "local_path": "/path/to/project"}'

# 响应: {"task_id": "a1b2c3d4", "status": "pending", "message": "..."}

# 2. 查询进度
curl http://localhost:8000/api/v1/tasks/a1b2c3d4

# 响应: {"task_id": "a1b2c3d4", "stage": "generating", "progress": 75, "message": "..."}

# 3. 获取文档结果
curl http://localhost:8000/api/v1/docs/a1b2c3d4

# 响应: {"task_id": "a1b2c3d4", "output_dir": "...", "files": {"00_Project_Overview.md": "..."}}
```

### 流水线阶段

| 阶段 | stage 值 | 说明 |
|------|----------|------|
| 等待中 | `pending` | 任务已创建，等待调度 |
| 解析中 | `parsing` | SemanticChunker 解析源码 |
| 提炼中 | `extracting` | KnowledgeExtractionEngine LLM 分析 |
| 增强中 | `augmenting` | KnowledgeAugmenter 生成概念解释 |
| 生成中 | `generating` | DocumentGenerationEngine 生成文档 |
| 已完成 | `completed` | 全部流程成功 |
| 失败 | `failed` | 某阶段异常 |

### 使用方法

```bash
# 1. 启动 FastAPI 服务
cd g:\Ai_Project\projectStudyHelper\ai-engine
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000

# 2. 在另一个终端运行测试
python tests/scripts/test_full_pipeline.py
```

### 验证内容

- [x] 服务启动并就绪
- [x] 分析任务提交成功
- [x] 任务正常完成（非超时/失败）
- [x] 输出目录存在
- [x] 核心文档生成（00_Project_Overview.md, 01_Core_Architecture.md, 03_Critical_Flows.md）
- [x] Markdown 文件内容非空
- [x] 包含小贴士引用块（💡 或 "小贴士"）

---

## 七、运行命令速查

### 基础命令

```bash
# 进入项目根目录
cd g:\Ai_Project\projectStudyHelper\ai-engine

# 运行全部测试（56 个）
python -m pytest tests/scripts/ -v

# 按模块运行
python -m pytest tests/scripts/test_parsing_logic.py       -v        # A. 静态解析
python -m pytest tests/scripts/test_enrichment_pipeline.py  -v        # B. 语义增强
python -m pytest tests/scripts/test_vector_storage.py       -v        # C. 向量存储

# 按测试类运行
python -m pytest tests/scripts/test_parsing_logic.py::TestTopologicalSort  -v
python -m pytest tests/scripts/test_parsing_logic.py::TestPageRank        -v
python -m pytest tests/scripts/test_enrichment_pipeline.py::TestDownstreamContext -v
python -m pytest tests/scripts/test_vector_storage.py::TestReranker      -v
```

### 高级命令

```bash
# 显示详细错误堆栈
python -m pytest tests/scripts/ -v --tb=long

# 生成报告文件（保存到 results 目录）
python -m pytest tests/scripts/ -v --tb=long > tests/results/test_results.txt 2>&1

# 只运行失败的上次测试
python -m pytest tests/scripts/ -v --lf

# 并行运行测试（需要 pytest-xdist）
python -m pytest tests/scripts/ -v -n auto

# 生成覆盖率报告
python -m pytest tests/scripts/ -v --cov=app --cov-report=html
```

---

## 八、注意事项

- **无需真实 API Key**：所有 LLM / Embedding 调用均通过 `unittest.mock` 模拟
- **不写入真实数据库**：ChromaDB 操作在内存中完成（或完全 Mock）
- **ChromaDB Windows 兼容性**：向量存储集成测试使用 Mock Collection，避免 Rust 后端 access violation
- **真实项目测试**：`TestRealProjectParsing` 使用 Project 19（`backend/easy_study_demo/storage/projects/19`）进行端到端验证
- **pytest 配置**：详见 [pytest.ini](file:///g:/Ai_Project/projectStudyHelper/ai-engine/pytest.ini)，asyncio_mode=auto
- **目录结构**：测试脚本位于 `tests/scripts/`，测试结果输出到 `tests/results/`

---

## 九、报告文件

| 文件 | 内容 |
|------|------|
| [test_results.txt](file:///g:/Ai_Project/projectStudyHelper/ai-engine/tests/results/test_results.txt) | pytest 原始输出日志 |
| [test_report.txt](file:///g:/Ai_Project/projectStudyHelper/ai-engine/tests/results/test_report.txt) | 中文详细测试报告 |

---

## 十、常见问题

### Q: 如何添加新的测试用例？

1. 在 `tests/scripts/` 目录下创建新的 `test_*.py` 文件
2. 或使用现有的测试文件，添加新的测试类/方法
3. 需要共享 Mock 数据时，在 `tests/scripts/conftest.py` 中添加 fixture

### Q: 测试结果输出到哪里？

- 测试报告默认保存在 `tests/results/` 目录
- 可以通过重定向命令自定义输出路径

### Q: 如何调试单个测试？

```bash
# 使用 -k 参数过滤测试名称
python -m pytest tests/scripts/ -v -k "test_topological"

# 使用 --pdb 进入调试模式
python -m pytest tests/scripts/test_parsing_logic.py::TestTopologicalSort -v --pdb
```
