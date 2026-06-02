"""
Java 后端回调载荷的 Pydantic DTO 模型（防腐层）

本模块定义了 AI Engine 向 Java 后端回调时必须遵守的严格 JSON 契约。
Java 后端只接受固定的 camelCase 字段名和结构，因此这些模型充当"防腐层"，
确保 Python 侧的内部数据结构在回调前被正确映射。

防腐层职责：
1. 隔离 Python 内部数据结构与 Java 后端期望的 JSON 格式
2. 通过 Pydantic Field 的 description 约束每个字段的语义
3. 通过 model_validator 保证跨字段的业务规则（如 endLine >= startLine）

使用方式：
    from app.models.java_dto import JavaCallbackPayload
    payload = JavaCallbackPayload(
        status="success",
        filePath="src/main/java/com/example/App.java",
        fileList=[{"filePath": "...", "role": "...", "importanceLevel": "高"}],
        chunkList=[FileChunkOutput(...)],
        summaryList=[FileSummaryOutput(...)],
        faqList=[FileFaqOutput(...)],
    )
    json_str = payload.model_dump_json(by_alias=True)
"""

from __future__ import annotations

import operator
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field, model_validator


class FileChunkOutput(BaseModel):
    """
    代码逻辑块输出

    对应 Java 后端 CompleteRequestDTO.ChunkInfo。
    描述源码文件中一个语义完整的逻辑块，绑定起止行号，
    前端双屏阅读器据此实现左侧解析卡片与右侧源码的精准对齐。
    """

    filePath: str = Field(
        default="",
        description="所属文件相对路径，Java 后端据此关联到 project_file 表的 fileId",
    )
    chunkTitle: str = Field(
        ...,
        description="逻辑块标题，简洁概括该段代码的功能",
        min_length=1,
        examples=["用户认证校验", "数据库连接池初始化"],
    )
    explanation: str = Field(
        ...,
        description="通俗易懂的大白话解释，屏蔽噪音语法，面向初学者",
        min_length=1,
    )
    startLine: int = Field(
        ...,
        ge=1,
        description="起始行号（1-based），对应 Monaco Editor 中的行号",
    )
    endLine: int = Field(
        ...,
        ge=1,
        description="结束行号（1-based），必须 >= startLine",
    )
    beginnerTrap: str = Field(
        default="",
        description="初学者易踩坑点，为空字符串表示无特殊陷阱",
    )
    isCoreLogic: bool = Field(
        default=True,
        description="是否为核心业务逻辑（影响前端卡片样式：核心=蓝色高亮，辅助=灰色）",
    )

    @model_validator(mode="after")
    def _validate_line_range(self) -> "FileChunkOutput":
        if self.endLine < self.startLine:
            raise ValueError(
                f"endLine ({self.endLine}) 必须 >= startLine ({self.startLine})"
            )
        return self


class FileSummaryOutput(BaseModel):
    """
    文件概要输出

    对应 Java 后端 CompleteRequestDTO.FileSummaryInfo。
    提供单个源码文件的高层抽象理解：模块归属、一句话概括、生活类比。
    """

    filePath: str = Field(
        default="",
        description="所属文件相对路径，Java 后端据此关联到 project_file 表的 fileId",
    )
    moduleName: str = Field(
        ...,
        description="模块名称，标识该文件所属的功能模块",
        min_length=1,
        examples=["用户认证模块", "数据持久层"],
    )
    oneLineSummary: str = Field(
        ...,
        description="不超过30个字的极简白话文定义，一语道破该文件的核心职责",
        min_length=1,
        max_length=60,
    )
    lifeAnalogy: str = Field(
        ...,
        description="用日常生活中的事物进行通俗类比，降低理解门槛",
        min_length=1,
        examples=["就像快递站的分拣员，负责把包裹按地址分类"],
    )


class FileFaqOutput(BaseModel):
    """
    文件级 FAQ 输出

    对应 Java 后端 CompleteRequestDTO.FileFaqInfo。
    针对初学者在阅读该文件时最容易产生的疑问，提供预判式解答。
    """

    filePath: str = Field(
        default="",
        description="所属文件相对路径，Java 后端据此关联到 project_file 表的 fileId",
    )
    question: str = Field(
        ...,
        description="初学者常见疑问，使用自然语言表述",
        min_length=1,
        examples=["为什么要用单例模式？直接 new 不行吗？"],
    )
    answer: str = Field(
        ...,
        description="对应解答，通俗易懂，避免使用过多术语",
        min_length=1,
    )


class TermOutput(BaseModel):
    """
    术语字典输出

    对应 Java 后端 CompleteRequestDTO.TermInfo。
    从源码中提取的框架级专有名词及其白话释义。
    """

    termKeyword: str = Field(
        ...,
        description="提取出的术语词汇（如 'AOP', 'StatefulWidget', 'DI'）",
        min_length=1,
    )
    definition: str = Field(
        ...,
        description="不超过30个字的极简白话文定义",
        min_length=1,
        max_length=60,
    )


class JavaCallbackPayload(BaseModel):
    """
    Java 后端回调载荷 - 顶层模型

    这是 AI Engine 完成分析后，通过 HTTP POST 回调给 Java 后端的完整 JSON 结构。
    Java 后端的反序列化器期望严格的 camelCase 字段名和固定的数组结构。

    回调地址：POST {JAVA_BACKEND_URL}/internal/api/projects/{project_id}/complete

    数据流向：
        源码项目 → AI Engine 分析 → JavaCallbackPayload → Java 后端 → 数据库 → 前端双屏阅读
    """

    status: str = Field(
        default="success",
        description="任务状态：success / failed",
        pattern=r"^(success|failed)$",
    )
    filePath: str = Field(
        default="",
        description="当前分析的源码文件相对路径，作为所有子资源的关联键",
        min_length=0,
    )
    fileList: List[Dict[str, Any]] = Field(
        default_factory=list,
        description=(
            "项目文件列表，每个元素为字典，包含 filePath / role / importanceLevel 字段。"
            "使用 List[dict] 而非强类型，因为文件条目的结构可能因项目类型不同而扩展"
        ),
    )
    chunkList: List[FileChunkOutput] = Field(
        default_factory=list,
        description="代码逻辑块列表，前端据此实现源码与解析卡片的行号对齐",
    )
    summaryList: List[FileSummaryOutput] = Field(
        default_factory=list,
        description="文件概要列表，提供每个文件的高层抽象理解",
    )
    faqList: List[FileFaqOutput] = Field(
        default_factory=list,
        description="FAQ 列表，针对初学者的预判式问答",
    )
    termList: List[TermOutput] = Field(
        default_factory=list,
        description="术语字典列表，从源码中提取的框架级专有名词及其白话释义",
    )
    errorMessage: Optional[str] = Field(
        default=None,
        description="错误信息（仅 status=failed 时有值）",
    )

    model_config = {
        "populate_by_name": True,
        "json_schema_extra": {
            "examples": [
                {
                    "status": "success",
                    "filePath": "src/main/java/com/example/controller/UserController.java",
                    "fileList": [
                        {
                            "filePath": "src/main/java/com/example/controller/UserController.java",
                            "role": "controller",
                            "importanceLevel": "高",
                        }
                    ],
                    "chunkList": [
                        {
                            "filePath": "src/main/java/com/example/controller/UserController.java",
                            "chunkTitle": "查询全部用户",
                            "explanation": "调用 Service 层获取所有用户数据并返回",
                            "startLine": 12,
                            "endLine": 18,
                            "beginnerTrap": "返回值是 ResponseEntity 而非直接 List",
                            "isCoreLogic": True,
                        }
                    ],
                    "summaryList": [
                        {
                            "filePath": "src/main/java/com/example/controller/UserController.java",
                            "moduleName": "UserController模块",
                            "oneLineSummary": "提供用户管理的 RESTful API 接口",
                            "lifeAnalogy": "就像餐厅的服务员，负责接待顾客并传递订单",
                        }
                    ],
                    "faqList": [
                        {
                            "filePath": "src/main/java/com/example/controller/UserController.java",
                            "question": "@RestController 和 @Controller 有什么区别？",
                            "answer": "@RestController = @Controller + @ResponseBody，所有方法返回值自动转 JSON",
                        }
                    ],
                }
            ]
        },
    }
