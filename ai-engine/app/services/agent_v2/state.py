"""
LangGraph 多智能体协作系统 - 状态定义

本模块定义了 DocGenerationState，即 LangGraph 工作流中各节点之间传递的共享状态。
使用 TypedDict 而非 Pydantic BaseModel 是 LangGraph 的惯例：
- LangGraph 的 StateGraph 要求状态为 TypedDict 形式
- 每个 Node 函数接收 state 并返回部分更新的 state（增量合并）
- Annotated[type, reducer] 语法用于指定字段的合并策略

状态字段分为三大类：
1. 输入上下文：由外部调用者注入，整个工作流只读
2. 过程变量：各 Agent 节点在协作过程中读写的中间态
3. 输出变量：最终映射到 JavaCallbackPayload 的结构化结果

合并策略说明：
- operator.add：列表追加，新值拼接到旧值后面（用于 doc_plan, retrieved_contexts 等）
- 默认（无 reducer）：标量覆盖，新值直接替换旧值（用于 str, int, dict 等）

设计原则：
- 状态必须包含足够的信息，使得任何节点都能独立工作
- final_payload 是 Extraction 节点的最终产出，直接符合 JavaCallbackPayload 的字典结构
- error_count 用于实现重试逻辑，防止 writer↔critic 无限循环
"""

from __future__ import annotations

import operator
from typing import Annotated, Any, Dict, List, Optional

from typing_extensions import TypedDict


class DocGenerationState(TypedDict, total=False):
    """
    文档生成工作流的全局状态

    LangGraph 的每个节点函数签名如下：
        def my_node(state: DocGenerationState) -> dict:
            return { "field_to_update": new_value }

    返回的字典会与当前状态合并（增量更新）。
    Annotated[type, reducer] 中的 reducer 决定合并方式：
    - operator.add：列表追加（新列表拼接到旧列表后面）
    - 无 reducer：标量覆盖（新值替换旧值）

    字段分类：
    ┌─────────────────────────────────────────────────────────┐
    │ 输入上下文（只读，由调用者注入）                          │
    │   project_id, file_path, ast_data                       │
    ├─────────────────────────────────────────────────────────┤
    │ 过程变量（各节点协作时读写）                              │
    │   doc_plan, retrieved_contexts, draft_content,           │
    │   qa_feedback, error_count                               │
    ├─────────────────────────────────────────────────────────┤
    │ 输出变量（最终映射到 JavaCallbackPayload）                │
    │   final_payload                                          │
    └─────────────────────────────────────────────────────────┘
    """

    # ================================================================
    # 输入上下文 — 由外部调用者注入，整个工作流中只读
    # ================================================================

    project_id: str
    """
    项目唯一标识符，由 Java 后端分配。
    用于回调时拼接 URL：POST /internal/api/projects/{project_id}/complete
    """

    file_path: str
    """
    当前正在处理的源码文件相对路径。
    例如："agent/react_agent.py"、"src/main/java/com/example/App.java"
    所有输出变量都以此路径为关联键。
    """

    ast_data: Dict[str, Any]
    """
    AST 解析器输出的结构化数据，来自 SemanticChunker。

    典型结构：
    {
        "chunks": [
            {"chunk_id": "...", "symbol_name": "...", "start_line": 10, "end_line": 25, ...},
        ],
        "edges": [
            {"source_id": "...", "target_id": "...", "edge_type": "calls"},
        ],
        "classes": [{"name": "Agent", "extends": "BaseAgent", ...}],
        "imports": ["from langchain import ..."],
    }

    该字段为 Planner Agent 提供代码结构信息，用于生成文档计划。
    """

    global_context: Dict[str, Any]
    """
    项目级全局上下文，由多文件批量分析调度器注入。

    当分析单个文件时，该字段为空字典 {}。
    当分析整个项目目录时，该字段包含跨文件的全局信息，帮助各节点
    理解当前文件在项目依赖拓扑中的位置，避免"上下文缺失"问题。

    典型结构：
    {
        "edges": [
            {"source_id": "UserController#getAllUsers", "target_id": "UserService#findAll", "edge_type": "calls"},
        ],
        "file_tree": {
            "src/main/java/com/example/controller/UserController.java": {"language": "java", "classes": ["UserController"]},
        },
        "total_files": 5,
        "class_map": {
            "UserController": "src/main/java/com/example/controller/UserController.java",
            "UserService": "src/main/java/com/example/service/UserService.java",
        },
    }

    Researcher 节点可据此理解跨文件依赖关系，
    Writer 节点可据此生成更准确的模块间交互说明。
    """

    # ================================================================
    # 过程变量 — 各 Agent 节点在协作过程中读写
    # ================================================================

    doc_plan: Annotated[List[Dict[str, Any]], operator.add]
    """
    文档生成计划，由 Planner Agent 输出。

    每个计划项描述一个待生成的文档段落：
    {
        "section_type": "chunk_analysis" | "module_summary" | "faq",
        "target_symbol": "ReactAgent.run",
        "priority": "high" | "medium" | "low",
        "planned_lines": [10, 25],
        "notes": "这是核心循环，需要重点解释"
    }

    Writer Agent 据此按优先级逐个生成内容。
    使用 operator.add 策略，允许多个 Planner 节点追加计划项。
    """

    retrieved_contexts: Annotated[List[Dict[str, Any]], operator.add]
    """
    检索到的上下文片段，由 Researcher Agent 输出。

    每个上下文片段包含：
    {
        "source_file": "agent/base_agent.py",
        "symbol_name": "BaseAgent",
        "summary": "所有 Agent 的基类，定义了 run() 接口",
        "relevance_score": 0.85
    }

    这些上下文帮助 Writer Agent 理解跨文件依赖关系，
    避免对某个函数的解释与其实际行为不一致。
    使用 operator.add 策略，允许多次检索追加结果。
    """

    draft_content: str
    """
    当前草稿内容，由 Writer Agent 输出。

    存储当前正在构建的文档片段（Markdown 格式）。
    Critic Agent 会读取此字段进行质量评审。
    标量字段，每次写入覆盖上一版草稿。
    """

    qa_feedback: str
    """
    质量评审反馈，由 Critic Agent 输出。

    可能的取值：
    - 空字符串 ""：草稿通过评审，可以进入输出阶段
    - "REVISE: 具体修改意见..."：草稿需要修改，Writer Agent 据此重写

    当反馈非空时，Writer Agent 需要根据意见修改草稿，
    然后再次提交评审。error_count 用于限制最大重试次数。
    """

    error_count: int
    """
    连续错误/重试计数器。

    每当 Critic 返回修改意见时递增，当 qa_feedback 为空时重置为 0。
    当 error_count >= max_critic_retry（默认 3）时，工作流强制终止并输出当前最佳结果。
    这防止了 Writer 和 Critic 之间的无限循环。
    """

    # ================================================================
    # 输出变量 — 最终映射到 JavaCallbackPayload 的结构化结果
    # ================================================================

    final_payload: Dict[str, Any]
    """
    最终输出载荷，由 Extraction Agent 生成。

    该字典直接符合 JavaCallbackPayload 的结构，包含：
    {
        "status": "success",
        "filePath": "src/main/java/...",
        "fileList": [...],
        "chunkList": [
            {"chunkTitle": "...", "explanation": "...", "startLine": 10, "endLine": 25, ...}
        ],
        "summaryList": [
            {"moduleName": "...", "oneLineSummary": "...", "lifeAnalogy": "..."}
        ],
        "faqList": [
            {"question": "...", "answer": "..."}
        ]
    }

    在工作流结束时，此字典通过 JavaCallbackPayload.model_validate() 校验后
    回调给 Java 后端。
    """
