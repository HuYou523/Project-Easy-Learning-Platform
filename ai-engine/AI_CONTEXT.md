# 角色与任务
你是一个资深的 Python 架构师。我们正在使用 FastAPI 开发 `ProjectStudyHelper` 的 AI 引擎端。
当前的任务是将一个旧的线性代码解析流水线，重构为基于 `LangGraph` 的多智能体协作系统。

# 核心架构约束
1. 框架依赖：主要使用 `FastAPI`, `LangGraph`, `Pydantic`, `LiteLLM` (或指定的 OpenAI 兼容 SDK)。
2. 防腐层设计：我们的系统最终必须将数据通过 HTTP POST 回调给 Java 后端。Java 后端只接受极其严格的 JSON 数组（包含 fileList, chunkList, summaryList, faqList）。
3. 质量保障：在生成文档和组装数据的过程中，必须要有类似集成测试的“校验/断言”思维。
4. 开发策略：采用“隔离重构、测试驱动”。先使用 Mock 数据跑通最小工作流，再接入真实的底层基座。

# 状态机 (State) 定义概念
我们需要维护一个 `DocGenerationState`，它不仅包含 Agent 运行时的草稿和计划，最终还必须包含能够直接映射为 Java 回调 payload 的 Pydantic 结构。