"""
提示词管理器

负责在项目启动时加载 agent_prompts.yaml，供 LangGraph 节点按名称获取对应的提示词。

使用方式：
    from app.core.prompt_manager import get_prompt, get_few_shots

    system_prompt = get_prompt("planner")
    few_shots = get_few_shots("writer")

设计原则：
    - 单例模式：YAML 文件只加载一次，后续调用直接从缓存读取
    - 延迟加载：首次调用时才读取文件，避免循环导入问题
    - 容错机制：角色不存在时返回空字符串/空列表并记录警告
"""
import logging
import os
from typing import Any, Dict, List, Optional

import yaml

logger = logging.getLogger(__name__)

_PROMPTS_FILE = os.path.join(
    os.path.dirname(os.path.dirname(__file__)),
    "prompts",
    "agent_prompts.yaml",
)

_cache: Optional[Dict[str, Any]] = None


def _load_prompts() -> Dict[str, Any]:
    """
    加载 YAML 提示词文件（带缓存）

    Returns:
        解析后的 YAML 字典，键为角色名（planner/researcher/writer/critic）
    """
    global _cache
    if _cache is not None:
        return _cache

    if not os.path.exists(_PROMPTS_FILE):
        logger.error(f"[PromptManager] 提示词文件不存在: {_PROMPTS_FILE}")
        _cache = {}
        return _cache

    try:
        with open(_PROMPTS_FILE, "r", encoding="utf-8") as f:
            _cache = yaml.safe_load(f) or {}
        logger.info(
            f"[PromptManager] 加载提示词文件成功 | "
            f"roles={list(_cache.keys())} | "
            f"path={_PROMPTS_FILE}"
        )
    except yaml.YAMLError as e:
        logger.error(f"[PromptManager] YAML 解析失败: {e}")
        _cache = {}
    except Exception as e:
        logger.error(f"[PromptManager] 加载提示词文件失败: {e}")
        _cache = {}

    return _cache


def get_prompt(role: str) -> str:
    """
    获取指定角色的 system_prompt

    Args:
        role: 角色名称（planner / researcher / writer / critic）

    Returns:
        该角色的系统提示词字符串，角色不存在时返回空字符串
    """
    data = _load_prompts()
    role_data = data.get(role)

    if role_data is None:
        logger.warning(f"[PromptManager] 角色不存在: {role}")
        return ""

    prompt = role_data.get("system_prompt", "")
    if not prompt:
        logger.warning(f"[PromptManager] 角色 '{role}' 的 system_prompt 为空")

    return prompt.strip()


def get_few_shots(role: str) -> List[Dict[str, str]]:
    """
    获取指定角色的 few_shots 示例列表

    Args:
        role: 角色名称（planner / researcher / writer / critic）

    Returns:
        few_shots 列表，每个元素包含 role 和 content 字段，
        角色不存在或无 few_shots 时返回空列表
    """
    data = _load_prompts()
    role_data = data.get(role)

    if role_data is None:
        logger.warning(f"[PromptManager] 角色不存在: {role}")
        return []

    few_shots = role_data.get("few_shots", [])
    if not few_shots:
        logger.debug(f"[PromptManager] 角色 '{role}' 无 few_shots 配置")

    return few_shots


def get_full_role_config(role: str) -> Dict[str, Any]:
    """
    获取指定角色的完整配置（system_prompt + few_shots）

    Args:
        role: 角色名称

    Returns:
        包含 system_prompt 和 few_shots 的字典，
        角色不存在时返回空字典
    """
    data = _load_prompts()
    return data.get(role, {})


def list_roles() -> List[str]:
    """
    列出所有可用的角色名称

    Returns:
        角色名称列表
    """
    data = _load_prompts()
    return list(data.keys())


def reload_prompts() -> None:
    """
    强制重新加载提示词文件

    用于开发阶段热更新提示词，无需重启服务。
    生产环境不建议频繁调用。
    """
    global _cache
    _cache = None
    _load_prompts()
    logger.info("[PromptManager] 提示词文件已重新加载")
