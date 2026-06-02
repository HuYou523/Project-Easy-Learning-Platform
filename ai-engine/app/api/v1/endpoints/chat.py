"""
项目智能问答 API 接口

提供基于大模型的 Agent 实时问答能力，支持 Function Calling 工具调用。

接口列表：
- POST /projects/{project_id}/chat  - 流式对话（SSE）
"""
import json
import logging
import uuid
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from openai import AsyncOpenAI
from pydantic import BaseModel, Field

from app.core.config import settings
from app.tools import execute_tool, get_all_tool_schemas

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/projects", tags=["chat"])

SYSTEM_PROMPT_TEMPLATE = (
    "你是一个专业的源码分析助手，正在帮助用户理解项目代码。\n"
    "项目ID: {project_id}\n\n"
    "你可以使用以下工具来获取项目的代码结构信息：\n"
    "- get_file_dependencies: 查询指定文件的依赖图、类定义、方法签名和调用关系\n\n"
    "请根据用户的问题，合理调用工具获取代码信息，然后给出准确、详细的回答。\n"
    "回答时请使用中文，语言通俗易懂，适合初学者理解。"
)


class ChatMessage(BaseModel):
    role: str = Field(..., description="消息角色: system/user/assistant/tool")
    content: Optional[str] = Field(None, description="消息文本内容")
    tool_call_id: Optional[str] = Field(None, description="工具调用ID（仅 role=tool 时需要）")
    tool_calls: Optional[List[Dict[str, Any]]] = Field(None, description="工具调用列表（仅 role=assistant 时需要）")


class ChatRequest(BaseModel):
    messages: List[ChatMessage] = Field(
        ...,
        description="对话历史消息列表，最后一条为用户当前提问",
        min_length=1,
    )
    model: Optional[str] = Field(
        default=None,
        description="指定使用的模型名称（可选，默认使用系统配置）",
    )
    temperature: float = Field(
        default=0.7,
        ge=0.0,
        le=2.0,
        description="生成温度，越高越随机",
    )
    max_tool_rounds: int = Field(
        default=5,
        ge=1,
        le=10,
        description="最大工具调用轮次，防止无限循环",
    )


class ChatErrorResponse(BaseModel):
    error: str = Field(description="错误信息")


def _build_openai_messages(messages: List[ChatMessage], project_id: str) -> List[Dict[str, Any]]:
    result: List[Dict[str, Any]] = [
        {"role": "system", "content": SYSTEM_PROMPT_TEMPLATE.format(project_id=project_id)}
    ]

    for msg in messages:
        if msg.role == "tool":
            entry: Dict[str, Any] = {
                "role": "tool",
                "tool_call_id": msg.tool_call_id or "",
                "content": msg.content or "",
            }
        elif msg.role == "assistant" and msg.tool_calls:
            entry = {
                "role": "assistant",
                "content": msg.content or "",
                "tool_calls": msg.tool_calls,
            }
        else:
            entry = {
                "role": msg.role,
                "content": msg.content or "",
            }
        result.append(entry)

    return result


def _sse_event(event: str, data: Any) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def _sse_data(data: Any) -> str:
    return f"data: {json.dumps(data, ensure_ascii=False)}\n\n"


async def _stream_chat(
    client: AsyncOpenAI,
    model: str,
    messages: List[Dict[str, Any]],
    tools: List[Dict[str, Any]],
    temperature: float,
    max_tool_rounds: int,
    project_id: str,
) -> Any:
    current_messages = list(messages)
    tool_schemas = tools

    for round_idx in range(max_tool_rounds + 1):
        try:
            stream = await client.chat.completions.create(
                model=model,
                messages=current_messages,
                tools=tool_schemas,
                temperature=temperature,
                stream=True,
                stream_options={"include_usage": True},
            )
        except Exception as e:
            logger.error(f"[Chat] LLM 请求异常: {e}", exc_info=True)
            yield _sse_event("error", {"message": f"大模型请求失败: {type(e).__name__}: {str(e)}"})
            return

        assistant_content = ""
        tool_calls_accum: Dict[int, Dict[str, Any]] = {}
        has_tool_calls = False

        try:
            async for chunk in stream:
                if not chunk.choices:
                    if hasattr(chunk, "usage") and chunk.usage:
                        yield _sse_event("usage", {
                            "prompt_tokens": chunk.usage.prompt_tokens,
                            "completion_tokens": chunk.usage.completion_tokens,
                            "total_tokens": chunk.usage.total_tokens,
                        })
                    continue

                delta = chunk.choices[0].delta

                if delta.content:
                    assistant_content += delta.content
                    yield _sse_data({"content": delta.content})

                if delta.tool_calls:
                    has_tool_calls = True
                    for tc in delta.tool_calls:
                        idx = tc.index
                        if idx not in tool_calls_accum:
                            tool_calls_accum[idx] = {
                                "id": tc.id or "",
                                "type": "function",
                                "function": {"name": "", "arguments": ""},
                            }
                        if tc.id:
                            tool_calls_accum[idx]["id"] = tc.id
                        if tc.function:
                            if tc.function.name:
                                tool_calls_accum[idx]["function"]["name"] += tc.function.name
                            if tc.function.arguments:
                                tool_calls_accum[idx]["function"]["arguments"] += tc.function.arguments

                if chunk.choices[0].finish_reason == "stop":
                    pass

        except Exception as e:
            logger.error(f"[Chat] 流式读取异常: {e}", exc_info=True)
            yield _sse_event("error", {"message": f"流式响应中断: {type(e).__name__}: {str(e)}"})
            return

        if not has_tool_calls:
            yield _sse_event("done", {"reason": "stop"})
            return

        sorted_indices = sorted(tool_calls_accum.keys())
        formatted_tool_calls = [tool_calls_accum[i] for i in sorted_indices]

        assistant_msg: Dict[str, Any] = {
            "role": "assistant",
            "content": assistant_content or None,
            "tool_calls": formatted_tool_calls,
        }
        current_messages.append(assistant_msg)

        for tc in formatted_tool_calls:
            func_name = tc["function"]["name"]
            func_args_str = tc["function"]["arguments"]
            tool_call_id = tc["id"]

            yield _sse_event("tool_call", {
                "tool_call_id": tool_call_id,
                "name": func_name,
                "arguments": func_args_str,
            })

            try:
                func_args = json.loads(func_args_str)
            except json.JSONDecodeError:
                func_args = {}

            try:
                tool_result = execute_tool(func_name, func_args)
            except Exception as e:
                logger.error(f"[Chat] 工具执行异常: {func_name}, {e}", exc_info=True)
                tool_result = json.dumps({"error": f"工具执行失败: {type(e).__name__}: {str(e)}"}, ensure_ascii=False)

            yield _sse_event("tool_result", {
                "tool_call_id": tool_call_id,
                "name": func_name,
                "result": tool_result,
            })

            current_messages.append({
                "role": "tool",
                "tool_call_id": tool_call_id,
                "content": tool_result,
            })

    yield _sse_event("done", {"reason": "max_rounds_reached"})


@router.post(
    "/{project_id}/chat",
    summary="项目智能问答（流式SSE）",
    description=(
        "基于大模型的 Agent 实时问答接口。"
        "支持 Function Calling：大模型可自动调用 get_file_dependencies 工具获取代码结构信息。"
        "返回 SSE 流式响应，格式为标准的 data: {...}\\n\\n。"
        "事件类型: message(内容增量), tool_call(工具调用), tool_result(工具结果), error(错误), done(完成), usage(用量统计)。"
    ),
)
async def chat_with_project(
    project_id: str,
    request: ChatRequest,
):
    from app.services.project_service import _find_task_id_by_project_id, _checkpoint_exists

    task_id = _find_task_id_by_project_id(project_id)
    if task_id is None:
        raise HTTPException(
            status_code=404,
            detail=f"项目 {project_id} 不存在或未完成轻量初始化",
        )

    if not _checkpoint_exists(task_id, "chunks.json"):
        raise HTTPException(
            status_code=400,
            detail=f"项目 {project_id} 尚未完成语义切片，请先执行轻量初始化",
        )

    api_key = settings.LLM_API_KEY
    base_url = settings.LLM_BASE_URL
    model = request.model or settings.LLM_DEFAULT_MODEL

    client = AsyncOpenAI(
        api_key=api_key,
        base_url=base_url,
        timeout=120.0,
    )

    openai_messages = _build_openai_messages(request.messages, project_id)
    tool_schemas = get_all_tool_schemas()

    return StreamingResponse(
        _stream_chat(
            client=client,
            model=model,
            messages=openai_messages,
            tools=tool_schemas,
            temperature=request.temperature,
            max_tool_rounds=request.max_tool_rounds,
            project_id=project_id,
        ),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
