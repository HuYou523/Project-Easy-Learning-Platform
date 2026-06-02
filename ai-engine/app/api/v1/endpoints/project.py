"""
项目分析 API 接口 (V2 Engine)

提供基于 LangGraph 多智能体的代码分析接口。

接口列表：
- POST /projects/analyze  - 提交 V2 LangGraph 分析任务（异步后台执行）
- GET  /projects/tasks/{task_id}  - 查询任务进度
- POST /projects/test_agent_v2  - LangGraph v2 多智能体流水线测试接口
"""
import logging
import uuid
from typing import Any, Dict

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException

from app.models.schemas import (
    AnalyzeRequestV2,
    AnalyzeResponseV2,
    TaskStatusResponse,
)
from app.services.project_service import (
    TaskStore,
    get_task_store,
    run_v2_analysis,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/projects", tags=["projects"])


def _get_store() -> TaskStore:
    return get_task_store()


@router.post(
    "/analyze",
    response_model=AnalyzeResponseV2,
    summary="提交 V2 LangGraph 分析任务",
    description=(
        "接收项目文件分析请求，使用 LangGraph 多智能体流水线在后台异步执行。"
        "流水线: planner → researcher → writer → critic → extractor。"
        "立即返回 task_id，通过 GET /projects/tasks/{task_id} 查询进度。"
        "完成后自动回调 Java 后端。"
    ),
)
async def analyze_project(
    request: AnalyzeRequestV2,
    background_tasks: BackgroundTasks,
    store: TaskStore = Depends(_get_store),
):
    task_id = uuid.uuid4().hex[:8]

    effective_path = request.effective_file_path()

    await store.create(
        task_id=task_id,
        project_id=request.project_id,
        action=request.action or "new",
    )

    ast_data = request.ast_data or {}

    background_tasks.add_task(
        run_v2_analysis,
        task_id,
        request.project_id,
        effective_path,
        ast_data,
    )

    logger.info(
        f"[任务 {task_id}] V2 分析任务已提交: "
        f"project_id={request.project_id}, file_path={effective_path}, action={request.action}"
    )

    return AnalyzeResponseV2(
        task_id=task_id,
        project_id=request.project_id,
        file_path=effective_path,
        status="PENDING",
    )


@router.get(
    "/tasks/{task_id}",
    response_model=TaskStatusResponse,
    summary="查询任务状态",
    description="根据 task_id 查询当前任务状态、进度百分比和阶段说明",
)
async def get_task_status(
    task_id: str,
    store: TaskStore = Depends(_get_store),
):
    info = await store.get(task_id)
    if info is None:
        raise HTTPException(status_code=404, detail=f"任务 {task_id} 不存在")

    return TaskStatusResponse(
        task_id=info.task_id,
        status=info.status,
        progress=info.progress,
        message=info.message,
        error=info.error,
        output_dir=info.output_dir,
        elapsed_seconds=info.elapsed_seconds,
    )


@router.post(
    "/test_agent_v2",
    summary="LangGraph v2 多智能体流水线测试",
    description=(
        "临时测试接口：使用内置 Mock 数据触发 LangGraph 多智能体分析流水线，"
        "返回符合 JavaCallbackPayload 规范的 JSON 响应。"
        "用于验证 planner → researcher → writer → critic → extractor "
        "的完整流转和重写循环逻辑。"
    ),
)
async def test_agent_v2() -> Dict[str, Any]:
    from app.services.agent_v2.graph import run_agentic_analysis
    from app.services.agent_v2.mock_data import MOCK_AST_USER_CONTROLLER

    logger.info("[TestAgentV2] 收到测试请求，启动 LangGraph 流水线...")

    try:
        payload = run_agentic_analysis(
            project_id="test-mock-001",
            file_path="src/main/java/com/example/controller/UserController.java",
            ast_data=MOCK_AST_USER_CONTROLLER,
        )

        logger.info(
            f"[TestAgentV2] 流水线执行成功 | "
            f"chunks={len(payload.get('chunkList', []))} | "
            f"summaries={len(payload.get('summaryList', []))} | "
            f"faqs={len(payload.get('faqList', []))}"
        )

        return payload

    except Exception as e:
        logger.error(f"[TestAgentV2] 流水线执行失败: {e}", exc_info=True)
        raise HTTPException(
            status_code=500,
            detail=f"LangGraph 流水线执行失败: {str(e)}",
        )
