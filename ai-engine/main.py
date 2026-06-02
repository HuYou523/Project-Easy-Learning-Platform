"""
ProjectStudyHelper AI-Engine 完整使用示例

本脚本演示 AI-Engine 的三大核心能力：
1. LangGraph 多智能体文档生成流水线（Dry Run 模式）
2. 防腐层 DTO 校验（JavaCallbackPayload）
3. FastAPI 服务启动

使用方式：
    python main.py              # 默认运行 LangGraph 流水线演示
    python main.py --server     # 启动 FastAPI 服务
    python main.py --validate   # 仅运行 DTO 校验测试
    python main.py --all        # 运行所有演示
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from pathlib import Path
from typing import Any, Dict

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s │ %(name)-40s │ %(levelname)-7s │ %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("main")


def demo_langgraph_pipeline() -> Dict[str, Any]:
    """
    演示 1：LangGraph 多智能体文档生成流水线

    使用 Mock 数据运行完整的 planner → researcher → writer → critic → extractor 流程，
    无需真实 LLM API 和 ChromaDB。
    """
    from app.services.agent_v2.graph import run_agentic_analysis
    from app.services.agent_v2.mock_data import MOCK_AST_USER_CONTROLLER

    print("\n" + "=" * 70)
    print("  演示 1：LangGraph 多智能体文档生成流水线 (Dry Run)")
    print("=" * 70)

    project_id = "demo-spring-001"
    file_path = "src/main/java/com/example/controller/UserController.java"

    print(f"\n输入参数:")
    print(f"  project_id : {project_id}")
    print(f"  file_path  : {file_path}")
    print(f"  ast_data   : MOCK_AST_USER_CONTROLLER ({len(MOCK_AST_USER_CONTROLLER['chunks'])} chunks)")

    print(f"\n启动流水线...\n")
    start = time.perf_counter()

    result = run_agentic_analysis(
        project_id=project_id,
        file_path=file_path,
        ast_data=MOCK_AST_USER_CONTROLLER,
    )

    elapsed = time.perf_counter() - start

    print(f"\n{'─' * 70}")
    print(f"流水线执行完毕 (耗时 {elapsed:.3f}s)")
    print(f"{'─' * 70}")

    print(f"\n输出结果:")
    print(f"  status      : {result.get('status')}")
    print(f"  filePath    : {result.get('filePath')}")
    print(f"  chunkList   : {len(result.get('chunkList', []))} 项")
    print(f"  summaryList : {len(result.get('summaryList', []))} 项")
    print(f"  faqList     : {len(result.get('faqList', []))} 项")

    if result.get("chunkList"):
        print(f"\n  ── chunkList 详情 ──")
        for i, chunk in enumerate(result["chunkList"], 1):
            print(f"  [{i}] {chunk['chunkTitle']}")
            print(f"      L{chunk['startLine']}-L{chunk['endLine']} | isCoreLogic={chunk['isCoreLogic']}")
            print(f"      {chunk['explanation'][:60]}...")
            if chunk.get("beginnerTrap"):
                print(f"      ⚠ 陷阱: {chunk['beginnerTrap'][:50]}...")

    if result.get("summaryList"):
        print(f"\n  ── summaryList 详情 ──")
        for s in result["summaryList"]:
            print(f"  模块: {s['moduleName']}")
            print(f"  概括: {s['oneLineSummary']}")
            print(f"  类比: {s['lifeAnalogy']}")

    if result.get("faqList"):
        print(f"\n  ── faqList 详情 ──")
        for i, faq in enumerate(result["faqList"], 1):
            print(f"  Q{i}: {faq['question']}")
            print(f"  A{i}: {faq['answer']}")

    return result


def demo_dto_validation() -> None:
    """
    演示 2：防腐层 DTO 校验

    展示 JavaCallbackPayload 的 Pydantic 校验能力，
    包括 Happy Path 和 Bad Path 的 ValidationError 拦截。
    """
    from pydantic import ValidationError

    from app.models.java_dto import (
        FileChunkOutput,
        FileFaqOutput,
        FileSummaryOutput,
        JavaCallbackPayload,
    )

    print("\n" + "=" * 70)
    print("  演示 2：防腐层 DTO 校验 (JavaCallbackPayload)")
    print("=" * 70)

    print("\n── 2.1 Happy Path：合法数据实例化 ──")
    payload = JavaCallbackPayload(
        status="success",
        filePath="src/main/java/com/example/controller/UserController.java",
        fileList=[
            {"filePath": "UserController.java", "role": "controller", "importanceLevel": "高"}
        ],
        chunkList=[
            FileChunkOutput(
                chunkTitle="用户认证校验",
                explanation="login 方法接收登录请求，委托 AuthService 验证凭证",
                startLine=15,
                endLine=28,
                beginnerTrap="注意 JWT 过期时间校验",
                isCoreLogic=True,
            )
        ],
        summaryList=[
            FileSummaryOutput(
                moduleName="用户认证模块",
                oneLineSummary="处理用户登录和令牌签发的 REST 控制器",
                lifeAnalogy="就像小区门禁系统，验证身份后才放行",
            )
        ],
        faqList=[
            FileFaqOutput(
                question="@RestController 和 @Controller 有什么区别？",
                answer="@RestController = @Controller + @ResponseBody",
            )
        ],
    )
    print(f"  ✅ 实例化成功 | status={payload.status} | chunks={len(payload.chunkList)}")

    print("\n── 2.2 默认值：status 自动填充 ──")
    empty_payload = JavaCallbackPayload()
    print(f"  ✅ 默认 status = '{empty_payload.status}'")

    print("\n── 2.3 Bad Path：必填项缺失拦截 ──")
    try:
        FileChunkOutput(explanation="测试", startLine=1, endLine=5)
    except ValidationError as e:
        print(f"  ✅ ValidationError 拦截成功: 缺少 chunkTitle")

    print("\n── 2.4 Bad Path：类型错误拦截 ──")
    try:
        FileChunkOutput(chunkTitle="测试", explanation="测试", startLine="abc", endLine=5)
    except ValidationError as e:
        print(f"  ✅ ValidationError 拦截成功: startLine='abc' 无法转为 int")

    print("\n── 2.5 序列化：model_dump() 输出 JSON 契约 ──")
    dump = payload.model_dump()
    print(f"  ✅ 序列化成功 | keys={list(dump.keys())}")
    print(f"  JSON (前 200 字符):")
    print(f"  {json.dumps(dump, ensure_ascii=False, indent=2)[:200]}...")


def demo_mock_data_and_tools() -> None:
    """
    演示 3：Mock 数据与占位工具

    展示 mock_data 中的三个常量和 tools.py 中的两个占位函数。
    """
    from app.services.agent_v2.mock_data import (
        MOCK_AST_USER_CONTROLLER,
        MOCK_DEPENDENCY_GRAPH,
        MOCK_TECH_DOC_SPRING,
    )
    from app.services.agent_v2.tools import query_dependency, search_tech_docs

    print("\n" + "=" * 70)
    print("  演示 3：Mock 数据与占位工具")
    print("=" * 70)

    print("\n── 3.1 MOCK_AST_USER_CONTROLLER ──")
    ast = MOCK_AST_USER_CONTROLLER
    print(f"  package : {ast['package_name']}")
    print(f"  imports : {len(ast['imports'])} 项")
    print(f"  chunks  : {len(ast['chunks'])} 项")
    for chunk in ast["chunks"]:
        print(f"    • {chunk['symbol_name']} ({chunk['node_type']}): L{chunk['start_line']}-L{chunk['end_line']}")

    print("\n── 3.2 MOCK_TECH_DOC_SPRING ──")
    print(f"  类型: str | 长度: {len(MOCK_TECH_DOC_SPRING)} 字符")
    print(f"  前 80 字: {MOCK_TECH_DOC_SPRING[:80]}...")

    print("\n── 3.3 MOCK_DEPENDENCY_GRAPH ──")
    print(f"  类型: str | 长度: {len(MOCK_DEPENDENCY_GRAPH)} 字符")
    print(f"  前 80 字: {MOCK_DEPENDENCY_GRAPH[:80]}...")

    print("\n── 3.4 search_tech_docs 工具 ──")
    result = search_tech_docs("@RestController", framework="spring")
    print(f"  返回: {len(result)} 字符 (MOCK_TECH_DOC_SPRING)")

    print("\n── 3.5 query_dependency 工具 ──")
    result = query_dependency("UserController")
    print(f"  返回: {len(result)} 字符 (MOCK_DEPENDENCY_GRAPH)")


def demo_fastapi_server() -> None:
    """
    演示 4：启动 FastAPI 服务

    启动完整的 FastAPI 应用，提供 REST API 接口。
    """
    print("\n" + "=" * 70)
    print("  演示 4：启动 FastAPI 服务")
    print("=" * 70)

    import uvicorn
    from app.core.config import settings

    print(f"\n  服务名称  : {settings.PROJECT_NAME}")
    print(f"  版本      : {settings.VERSION}")
    print(f"  监听地址  : http://{settings.HOST}:{settings.PORT}")
    print(f"  API 文档  : http://{settings.HOST}:{settings.PORT}/docs")
    print(f"  ReDoc     : http://{settings.HOST}:{settings.PORT}/redoc")
    print(f"\n  可用接口:")
    print(f"    POST /api/v1/projects/analyze             - 提交轻量初始化任务")
    print(f"    POST /api/v1/projects/{{id}}/analyze/file  - 单文件深度分析")
    print(f"    GET  /api/v1/projects/tasks/{{task_id}}    - 查询任务状态")
    print(f"    GET  /api/v1/projects/{{task_id}}/docs     - 获取文档结果")
    print(f"    POST /api/v1/projects/test_agent_v2       - LangGraph v2 测试")
    print(f"    POST /api/v1/projects/{{id}}/chat          - 项目智能问答(SSE)")
    print(f"\n  启动中...\n")

    uvicorn.run(
        "app.main:app",
        host=settings.HOST,
        port=settings.PORT,
        reload=settings.DEBUG,
        log_level="info",
    )


def main():
    parser = argparse.ArgumentParser(
        description="ProjectStudyHelper AI-Engine",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  python main.py              运行 LangGraph 流水线演示
  python main.py --server     启动 FastAPI 服务
  python main.py --validate   运行 DTO 校验测试
  python main.py --all        运行所有演示
        """,
    )
    parser.add_argument("--server", action="store_true", help="启动 FastAPI 服务")
    parser.add_argument("--validate", action="store_true", help="运行 DTO 校验测试")
    parser.add_argument("--all", action="store_true", help="运行所有演示（不含服务启动）")

    args = parser.parse_args()

    if args.server:
        demo_fastapi_server()
        return

    if args.all:
        demo_mock_data_and_tools()
        demo_langgraph_pipeline()
        demo_dto_validation()
        return

    if args.validate:
        demo_dto_validation()
        return

    demo_langgraph_pipeline()


if __name__ == "__main__":
    main()
