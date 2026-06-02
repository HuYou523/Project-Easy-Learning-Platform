"""
API 请求与响应的 Pydantic 模型定义

V2 共享模型（供 v1/v2 路由共用）：
- AnalyzeRequestV2  - V2 LangGraph 分析请求
- AnalyzeResponseV2 - V2 异步分析响应
- TaskStatusResponse - 任务状态查询响应
"""
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class AnalyzeRequestV2(BaseModel):
    """
    V2 分析请求体

    兼容两种调用方：
    1. Java 后端：发送 project_path + project_id + action（项目级分析）
    2. 前端/Swagger：发送 file_path + project_id + ast_data（文件级分析）

    当 file_path 未提供时，自动回退到 project_path。
    """

    project_id: str = Field(
        ...,
        description="项目唯一标识符，由 Java 后端分配",
        min_length=1,
    )
    file_path: Optional[str] = Field(
        default=None,
        description="当前分析的源码文件相对路径，为空时回退到 project_path",
        examples=["src/main/java/com/example/controller/UserController.java"],
    )
    project_path: Optional[str] = Field(
        default=None,
        description="项目源码目录绝对路径（Java 后端调用时使用），file_path 为空时作为回退",
        examples=["G:\\Ai_Project\\projectStudyHelper\\backend\\easy_study_demo\\storage\\projects\\1\\source"],
    )
    action: Optional[str] = Field(
        default="new",
        description="操作类型: new(全新解析) / force(强制重解析) / resume(断点续传)",
        pattern=r"^(new|force|resume)$",
    )
    ast_data: Optional[Dict[str, Any]] = Field(
        default=None,
        description="AST 解析器输出的结构化数据，为空时使用内置 Mock 数据",
    )

    def effective_file_path(self) -> str:
        if self.file_path:
            return self.file_path
        if self.project_path:
            return self.project_path
        return ""


class AnalyzeResponseV2(BaseModel):
    """V2 异步分析响应体"""

    task_id: str = Field(..., description="任务 ID，用于查询执行结果")
    project_id: str = Field(..., description="项目 ID")
    file_path: str = Field(..., description="分析的文件路径")
    status: str = Field(..., description="任务状态", pattern="^PENDING$")


class TaskStatusResponse(BaseModel):
    task_id: str = Field(..., description="任务 ID")
    status: str = Field(..., description="任务状态: PENDING/RUNNING/SUCCESS/FAILED")
    progress: int = Field(..., description="进度百分比 0-100", ge=0, le=100)
    message: str = Field(..., description="当前阶段说明或错误信息")
    error: Optional[str] = Field(None, description="错误详情（仅 FAILED 时有值）")
    output_dir: Optional[str] = Field(None, description="输出目录路径（仅 SUCCESS 时有值）")
    elapsed_seconds: Optional[float] = Field(None, description="已耗时秒数")
