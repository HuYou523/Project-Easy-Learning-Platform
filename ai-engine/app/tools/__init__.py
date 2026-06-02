"""
Agent 工具封装层

将 semantic_chunker 的 AST 解析能力封装为符合 OpenAI Function Calling 规范的工具函数，
供大模型在对话中按需调用。
"""
import json
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

from app.core.config import settings
from app.services.project_service import _find_task_id_by_project_id, _checkpoint_exists, _load_checkpoint
from app.utils.semantic_chunker.models import ParsedProject

logger = logging.getLogger(__name__)


class FileDependenciesInput(BaseModel):
    get_file_dependencies: Optional["FileDependenciesParams"] = Field(
        default=None,
        description="查询指定文件的依赖图信息",
    )


class FileDependenciesParams(BaseModel):
    project_id: str = Field(
        ...,
        description="项目唯一标识符（对应 Java 后端的 projectId）",
        min_length=1,
    )
    file_path: str = Field(
        ...,
        description="需要查询的源码文件相对路径（如 agent/react_agent.py）",
        min_length=1,
    )


FileDependenciesInput.model_rebuild()

GET_FILE_DEPENDENCIES_SCHEMA: Dict[str, Any] = {
    "type": "function",
    "function": {
        "name": "get_file_dependencies",
        "description": (
            "查询指定源码文件的依赖图信息。"
            "返回该文件的导入列表、类/接口定义、方法签名、以及与其他文件的依赖关系。"
            "当用户询问代码结构、模块关系、调用链等问题时应调用此工具。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "project_id": {
                    "type": "string",
                    "description": "项目唯一标识符（对应 Java 后端的 projectId）",
                },
                "file_path": {
                    "type": "string",
                    "description": "需要查询的源码文件相对路径（如 agent/react_agent.py）",
                },
            },
            "required": ["project_id", "file_path"],
        },
    },
}


def _resolve_file_info(parsed: ParsedProject, file_path: str) -> Optional[Dict[str, Any]]:
    source_root = Path(parsed.project_path).resolve()

    target_file = None
    for fi in parsed.files:
        if fi.file_path.endswith(file_path) or file_path.endswith(fi.file_path):
            target_file = fi
            break

    if target_file is None:
        for fi in parsed.files:
            try:
                rel = str(Path(fi.file_path).resolve().relative_to(source_root)).replace("\\", "/")
                if rel == file_path:
                    target_file = fi
                    break
            except ValueError:
                continue

    return target_file


def execute_get_file_dependencies(project_id: str, file_path: str) -> str:
    task_id = _find_task_id_by_project_id(project_id)
    if task_id is None:
        return json.dumps({"error": f"未找到项目 {project_id} 的分析任务，请先执行轻量初始化"}, ensure_ascii=False)

    if not _checkpoint_exists(task_id, "chunks.json"):
        return json.dumps({"error": f"项目 {project_id} 尚未完成语义切片，请先执行轻量初始化"}, ensure_ascii=False)

    ckpt = _load_checkpoint(task_id, "chunks.json")
    if ckpt is None:
        return json.dumps({"error": "chunks.json 加载失败"}, ensure_ascii=False)

    try:
        parsed = ParsedProject.model_validate(ckpt)
    except Exception as e:
        return json.dumps({"error": f"ParsedProject 反序列化失败: {e}"}, ensure_ascii=False)

    target_file = _resolve_file_info(parsed, file_path)
    if target_file is None:
        available = []
        source_root = Path(parsed.project_path).resolve()
        for fi in parsed.files[:20]:
            try:
                available.append(str(Path(fi.file_path).resolve().relative_to(source_root)).replace("\\", "/"))
            except ValueError:
                available.append(fi.file_path)
        return json.dumps({
            "error": f"文件 {file_path} 未在项目中找到",
            "available_files": available,
        }, ensure_ascii=False)

    file_chunks = [c for c in parsed.chunks if c.file_path == target_file.file_path]

    related_edges = []
    for edge in parsed.edges:
        if target_file.file_path in edge.source_id or target_file.file_path in edge.target_id:
            related_edges.append({
                "source": edge.source_id,
                "target": edge.target_id,
                "type": edge.edge_type.value if hasattr(edge.edge_type, "value") else str(edge.edge_type),
                "weight": edge.weight,
            })

    classes_info = []
    for cls in target_file.classes:
        classes_info.append({
            "name": cls.name,
            "type": cls.node_type.value if hasattr(cls.node_type, "value") else str(cls.node_type),
            "extends": cls.extends,
            "implements": cls.implements,
            "methods": cls.method_names,
            "modifiers": cls.modifiers,
            "line_range": f"{cls.start_line}-{cls.end_line}",
        })

    chunks_info = []
    for chunk in file_chunks:
        chunks_info.append({
            "symbol": chunk.symbol_name,
            "type": chunk.node_type.value if hasattr(chunk.node_type, "value") else str(chunk.node_type),
            "line_range": f"{chunk.start_line}-{chunk.end_line}",
            "calls": chunk.calls[:10],
            "class_name": chunk.class_name,
            "modifiers": chunk.modifiers,
        })

    result = {
        "file_path": file_path,
        "language": target_file.language,
        "total_lines": target_file.total_lines,
        "imports": target_file.imports[:30],
        "classes": classes_info,
        "top_level_functions": target_file.functions,
        "chunks": chunks_info,
        "dependency_edges": related_edges[:50],
        "total_chunks": len(file_chunks),
        "total_edges": len(related_edges),
    }

    return json.dumps(result, ensure_ascii=False)


TOOL_REGISTRY: Dict[str, Any] = {
    "get_file_dependencies": {
        "schema": GET_FILE_DEPENDENCIES_SCHEMA,
        "executor": execute_get_file_dependencies,
    },
}


def get_all_tool_schemas() -> List[Dict[str, Any]]:
    return [t["schema"] for t in TOOL_REGISTRY.values()]


def execute_tool(tool_name: str, arguments: Dict[str, Any]) -> str:
    tool = TOOL_REGISTRY.get(tool_name)
    if tool is None:
        return json.dumps({"error": f"未知工具: {tool_name}"}, ensure_ascii=False)

    try:
        return tool["executor"](**arguments)
    except Exception as e:
        logger.error(f"工具执行异常: {tool_name}, args={arguments}, error={e}", exc_info=True)
        return json.dumps({"error": f"工具执行失败: {type(e).__name__}: {str(e)}"}, ensure_ascii=False)
