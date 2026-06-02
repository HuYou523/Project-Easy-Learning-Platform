"""
跨文件文档一致性仲裁器 (ConsistencyChecker)

在多文件并发分析完成后、回调 Java 后端之前，对 termList 中跨文件共享的术语
进行全局语义一致性审查，自动检测并修复以下三类问题：

1. MERGE（需要融合）：核心本质相同但表述不同 → 生成统一定义
2. KEEP_SEPARATE（合理差异）：同名但指代不同业务实体 → 保留原样
3. CONFLICT（存在矛盾）：严重技术矛盾或幻觉 → 以专业角度纠正

工作流程：
- 入口：cross_file_consistency_check(all_file_payloads)
- 构建 concept_map → 筛选共享概念 → asyncio.gather 并发仲裁 → 回写 payload

使用方式（在 project_service._run_multi_file_analysis 中）：
    from app.utils.knowledge_engine.consistency_checker import cross_file_consistency_check

    # 在聚合各文件 payload 之后、merge 之前调用：
    corrected_payloads = await cross_file_consistency_check(per_file_payloads)
    # 然后用 corrected_payloads 替代原始 payloads 进行 merge
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections import defaultdict
from typing import Any, Dict, List, Optional, Tuple

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI
from pydantic import BaseModel, Field

from app.core.config import ai_settings
from app.core.prompt_manager import get_full_role_config, get_prompt

logger = logging.getLogger(__name__)

# ============================================================
# Pydantic 结构化输出模型（LLM 必须遵守的 JSON Schema）
# ============================================================


class ConsistencyVerdict(BaseModel):
    """
    单个术语的仲裁判定结果。

    LLM 必须为每个共享术语输出此结构，三个 verdict 互斥。
    """

    term: str = Field(
        description="被审查的术语关键词（与输入保持一致）",
    )
    verdict: str = Field(
        description=(
            "仲裁判定：MERGE（核心本质相同，表述不同，需要统一）| "
            "KEEP_SEPARATE（同名但指代不同业务实体，保留差异）| "
            "CONFLICT（存在严重技术矛盾或幻觉，需要纠正）"
        ),
        pattern=r"^(MERGE|KEEP_SEPARATE|CONFLICT)$",
    )
    unified_definition: str = Field(
        description=(
            "统一定义：对于 MERGE，输出融合后的严谨定义；"
            "对于 CONFLICT，输出纠正后的专业定义；"
            "对于 KEEP_SEPARATE，输出空字符串 ''"
        ),
    )
    reason: str = Field(
        description="简明判定理由（1-2 句话），说明为何做出此判定",
    )


class ArbitrationResult(BaseModel):
    """
    批量仲裁结果，LLM 一次调用输出多个术语的判定。
    """

    results: List[ConsistencyVerdict] = Field(
        description="对所有输入术语的仲裁结果列表，每个术语对应一条",
    )


# ============================================================
# 提示词加载（从 agent_prompts.yaml 的 consistency_checker 角色读取）
# ============================================================


def _get_system_prompt() -> str:
    """从 YAML 加载仲裁系统提示词"""
    return get_prompt("consistency_checker")


def _get_user_template() -> str:
    """从 YAML 加载仲裁用户消息模板"""
    config = get_full_role_config("consistency_checker")
    return config.get("user_template", "")


# ============================================================
# LLM 客户端（复用 fast_llm 配置：轻量 + 温度=0 保证确定性）
# ============================================================

def _get_arbitration_llm() -> ChatOpenAI:
    """
    获取仲裁专用 LLM 客户端。

    使用 fast_llm 模型配置（默认 qwen3.5-flash, temperature=0），
    因为仲裁任务本质上是模式识别 + 文本比对，不需要高创造性。
    温度=0 保证判定结果具有确定性。
    """
    return ChatOpenAI(
        model=ai_settings.fast_llm_model,
        temperature=0.0,  # 仲裁必须确定，不允许随机性
        max_tokens=ai_settings.fast_llm_max_tokens,
        api_key=ai_settings.effective_api_key,
        base_url=ai_settings.effective_base_url,
    )


# ============================================================
# 核心处理逻辑
# ============================================================

def _build_concept_map(
    all_file_payloads: List[Dict[str, Any]],
) -> Dict[str, List[Dict[str, str]]]:
    """
    从所有 payload 的 termList 中提取术语，构建概念→文件映射。

    Args:
        all_file_payloads: 每个元素是一个单文件的分析结果 dict

    Returns:
        {
            "JWT": [
                {"file": "AuthService.java", "desc": "无状态认证令牌"},
                {"file": "JwtFilter.java", "desc": "用于安全传输用户身份信息"},
            ],
            ...
        }
    """
    concept_map: Dict[str, List[Dict[str, str]]] = defaultdict(list)

    for payload in all_file_payloads:
        file_path = payload.get("filePath", "unknown")
        term_list = payload.get("termList", [])

        for term in term_list:
            if isinstance(term, dict):
                keyword = term.get("termKeyword", "").strip()
                definition = term.get("definition", "").strip()
            else:
                # 兼容 Pydantic 模型
                keyword = getattr(term, "termKeyword", "").strip()
                definition = getattr(term, "definition", "").strip()

            if not keyword:
                continue

            concept_map[keyword].append({
                "file": file_path,
                "desc": definition,
            })

    return dict(concept_map)


def _filter_shared_concepts(
    concept_map: Dict[str, List[Dict[str, str]]],
    min_file_count: int = 2,
) -> Dict[str, List[Dict[str, str]]]:
    """
    筛选出被多个文件引用的概念（关联文件数 >= min_file_count）。
    """
    return {
        concept: entries
        for concept, entries in concept_map.items()
        if len(entries) >= min_file_count
    }


def _format_concept_entries(
    concept: str,
    entries: List[Dict[str, str]],
) -> str:
    """
    将单个术语的多文件解释格式化为 LLM 可读文本。
    """
    lines = [f"## 术语: `{concept}`\n"]
    lines.append(f"该术语在 {len(entries)} 个文件中出现：\n")

    for i, entry in enumerate(entries, 1):
        lines.append(
            f"### 来源 {i}: `{entry['file']}`\n"
            f"> 解释: {entry['desc']}\n"
        )

    return "\n".join(lines)


async def _arbitrate_concepts_batch(
    concepts_batch: List[Tuple[str, List[Dict[str, str]]]],
    llm: ChatOpenAI,
) -> List[ConsistencyVerdict]:
    """
    对一批术语执行 LLM 仲裁。

    Args:
        concepts_batch: [(概念名, [{"file": ..., "desc": ...}, ...]), ...]
        llm: 仲裁 LLM 客户端

    Returns:
        仲裁结果列表

    Raises:
        异常由调用方通过 return_exceptions 捕获
    """
    concept_names = [c[0] for c in concepts_batch]

    # 构建用户消息
    formatted_entries = []
    for concept, entries in concepts_batch:
        formatted_entries.append(_format_concept_entries(concept, entries))

    user_content = _get_user_template().format(
        concept_entries="\n---\n".join(formatted_entries),
        count=len(concepts_batch),
    )

    messages = [
        SystemMessage(content=_get_system_prompt()),
        HumanMessage(content=user_content),
    ]

    try:
        structured_llm = llm.with_structured_output(ArbitrationResult)
        result: ArbitrationResult = await structured_llm.ainvoke(messages)

        logger.info(
            f"[ConsistencyChecker] 批次仲裁完成: "
            f"concepts={concept_names}, results={len(result.results)}"
        )

        # 验证返回结果数量与输入一致
        if len(result.results) != len(concepts_batch):
            logger.warning(
                f"[ConsistencyChecker] 结果数量不匹配: "
                f"expected={len(concepts_batch)}, got={len(result.results)}"
            )

        return result.results

    except Exception as e:
        logger.error(
            f"[ConsistencyChecker] 批次仲裁失败: "
            f"concepts={concept_names}, error={type(e).__name__}: {e}"
        )
        raise


def _parse_fallback_verdict(
    raw_text: str,
    concepts_batch: List[Tuple[str, List[Dict[str, str]]]],
) -> List[ConsistencyVerdict]:
    """
    当 structured_output 失败时，手动解析 LLM 的原始 JSON 输出。

    尝试多种 JSON 修复策略：
    1. 去除 markdown 代码块标记
    2. 修复常见 JSON 语法问题
    3. 逐个提取 results 数组
    """
    import re

    text = raw_text.strip()
    text = text.removeprefix("```json").removeprefix("```").removesuffix("```").strip()

    # 修复尾逗号
    text = re.sub(r',\s*}', '}', text)
    text = re.sub(r',\s*]', ']', text)
    # 修复 Python 风格布尔值
    text = re.sub(r':\s*True\b', ': true', text)
    text = re.sub(r':\s*False\b', ': false', text)

    try:
        data = json.loads(text)
        if isinstance(data, dict) and "results" in data:
            return [
                ConsistencyVerdict(**item)
                for item in data["results"]
            ]
    except (json.JSONDecodeError, Exception) as e:
        logger.warning(f"[ConsistencyChecker] 手动 JSON 解析也失败: {e}")

    # 最终回退：全部标记为 MERGE 并保持首个定义
    logger.warning(
        f"[ConsistencyChecker] 无法解析 LLM 输出，使用保守回退策略 "
        f"(全部 MERGE 为首个定义)"
    )
    fallback_results: List[ConsistencyVerdict] = []
    for concept, entries in concepts_batch:
        first_desc = entries[0]["desc"] if entries else ""
        fallback_results.append(ConsistencyVerdict(
            term=concept,
            verdict="MERGE",
            unified_definition=first_desc,
            reason="LLM 输出解析失败，保守回退为首个文件的定义",
        ))
    return fallback_results


def _apply_arbitration_results(
    all_file_payloads: List[Dict[str, Any]],
    all_verdicts: List[ConsistencyVerdict],
) -> List[Dict[str, Any]]:
    """
    将仲裁结果回写到各 payload 的 termList 中。

    回写规则：
    - MERGE：所有文件的该术语 definition 统一为 unified_definition
    - CONFLICT：所有文件的该术语 definition 纠正为 unified_definition
    - KEEP_SEPARATE：保留各文件原有定义不变
    """
    # 构建快速查找表：{termName: verdict}
    verdict_map: Dict[str, ConsistencyVerdict] = {}
    for v in all_verdicts:
        verdict_map[v.term] = v

    stats = {"merged": 0, "conflict": 0, "kept": 0, "unchanged": 0}

    for payload in all_file_payloads:
        term_list = payload.get("termList", [])
        for term in term_list:
            if isinstance(term, dict):
                keyword = term.get("termKeyword", "").strip()
            else:
                keyword = getattr(term, "termKeyword", "").strip()

            verdict = verdict_map.get(keyword)
            if verdict is None:
                stats["unchanged"] += 1
                continue

            if verdict.verdict == "MERGE":
                if isinstance(term, dict):
                    term["definition"] = verdict.unified_definition
                else:
                    term.definition = verdict.unified_definition
                stats["merged"] += 1

            elif verdict.verdict == "CONFLICT":
                if isinstance(term, dict):
                    term["definition"] = verdict.unified_definition
                else:
                    term.definition = verdict.unified_definition
                stats["conflict"] += 1

            elif verdict.verdict == "KEEP_SEPARATE":
                stats["kept"] += 1

    logger.info(
        f"[ConsistencyChecker] 回写完成: "
        f"MERGE={stats['merged']}, CONFLICT={stats['conflict']}, "
        f"KEEP_SEPARATE={stats['kept']}, unchanged={stats['unchanged']}"
    )
    return all_file_payloads


# ============================================================
# 公开 API — 主入口函数
# ============================================================

async def cross_file_consistency_check(
    all_file_payloads: List[Dict[str, Any]],
    batch_size: int = 8,
    max_concurrency: int = 5,
) -> List[Dict[str, Any]]:
    """
    跨文件文档一致性仲裁器 — 主入口。

    工作流程：
    1. 从所有 payload 的 termList 构建 concept_map
    2. 筛选出被 >= 2 个文件引用的共享概念
    3. 按 batch_size 分批，使用 asyncio.gather 并发调用 LLM 进行仲裁
    4. 根据仲裁结果（MERGE/CONFLICT/KEEP_SEPARATE）回写 payload
    5. 返回更新后的 payload 列表

    Args:
        all_file_payloads: 各文件的分析结果列表（每个元素是 JavaCallbackPayload 形状的 dict）
        batch_size: 每批最多处理的术语数（避免单次 LLM 调用过长）
        max_concurrency: 最大并发批次数（控制 LLM 请求并发量）

    Returns:
        经过一致性修正后的 payload 列表（与输入结构相同）

    Raises:
        不会因单个批次的仲裁失败而抛出异常——失败的批次采用保守回退策略
        （全部 MERGE 为首个文件定义），确保整个流程不会阻塞。
    """
    if not all_file_payloads:
        logger.info("[ConsistencyChecker] 无 payload，跳过")
        return all_file_payloads

    # ── 步骤 1: 构建概念映射 ──
    concept_map = _build_concept_map(all_file_payloads)
    logger.info(
        f"[ConsistencyChecker] 提取到 {len(concept_map)} 个唯一术语, "
        f"来自 {len(all_file_payloads)} 个文件"
    )

    # ── 步骤 2: 筛选共享概念 ──
    shared = _filter_shared_concepts(concept_map, min_file_count=2)
    if not shared:
        logger.info(
            "[ConsistencyChecker] 无跨文件共享术语（所有术语仅出现在单个文件中），"
            "跳过一致性检查"
        )
        return all_file_payloads

    logger.info(
        f"[ConsistencyChecker] 发现 {len(shared)} 个跨文件共享术语, "
        f"总关联条目数: {sum(len(v) for v in shared.values())}"
    )

    # ── 步骤 3: 按 batch_size 分批 ──
    shared_items = list(shared.items())
    batches = [
        shared_items[i : i + batch_size]
        for i in range(0, len(shared_items), batch_size)
    ]
    logger.info(
        f"[ConsistencyChecker] 分为 {len(batches)} 个批次, "
        f"batch_size={batch_size}, max_concurrency={max_concurrency}"
    )

    # ── 步骤 4: 使用 Semaphore 控制并发调用 LLM ──
    llm = _get_arbitration_llm()
    semaphore = asyncio.Semaphore(max_concurrency)

    async def _arbitrate_with_limit(
        batch: List[Tuple[str, List[Dict[str, str]]]],
        batch_idx: int,
    ) -> Tuple[int, List[ConsistencyVerdict]]:
        """带限流的批次仲裁包装"""
        async with semaphore:
            logger.info(
                f"[ConsistencyChecker] 批次 {batch_idx}/{len(batches)} 开始, "
                f"术语数={len(batch)}"
            )
            try:
                verdicts = await _arbitrate_concepts_batch(batch, llm)
                return (batch_idx, verdicts)
            except Exception:
                # 尝试 fallback 手动解析
                try:
                    raw = await llm.ainvoke([
                        SystemMessage(content=_get_system_prompt()),
                        HumanMessage(
                            content=_get_user_template().format(
                                concept_entries="\n---\n".join(
                                    _format_concept_entries(c, e) for c, e in batch
                                ),
                                count=len(batch),
                            )
                        ),
                    ])
                    verdicts = _parse_fallback_verdict(str(raw.content), batch)
                    return (batch_idx, verdicts)
                except Exception as fallback_error:
                    logger.error(
                        f"[ConsistencyChecker] 批次 {batch_idx} 仲裁及回退均失败: "
                        f"{type(fallback_error).__name__}"
                    )
                    # 最终回退：全部 MERGE 为首个定义
                    verdicts = _parse_fallback_verdict("", batch)
                    return (batch_idx, verdicts)

    tasks = [
        _arbitrate_with_limit(batch, i + 1)
        for i, batch in enumerate(batches)
    ]

    results = await asyncio.gather(*tasks, return_exceptions=True)

    # ── 步骤 5: 收集所有仲裁结果 ──
    all_verdicts: List[ConsistencyVerdict] = []
    failed_batch_count = 0

    for result in results:
        if isinstance(result, Exception):
            failed_batch_count += 1
            logger.error(
                f"[ConsistencyChecker] 批次执行异常: "
                f"{type(result).__name__}: {result}"
            )
            continue
        _, verdicts = result
        all_verdicts.extend(verdicts)

    if failed_batch_count > 0:
        logger.warning(
            f"[ConsistencyChecker] {failed_batch_count}/{len(batches)} 个批次失败, "
            f"已成功收集 {len(all_verdicts)} 条仲裁结果"
        )

    # ── 步骤 6: 记录仲裁统计 ──
    verdict_counts = {"MERGE": 0, "KEEP_SEPARATE": 0, "CONFLICT": 0}
    for v in all_verdicts:
        if v.verdict in verdict_counts:
            verdict_counts[v.verdict] += 1
    logger.info(
        f"[ConsistencyChecker] 仲裁统计: "
        f"MERGE={verdict_counts['MERGE']}, "
        f"KEEP_SEPARATE={verdict_counts['KEEP_SEPARATE']}, "
        f"CONFLICT={verdict_counts['CONFLICT']}"
    )

    # 记录 MERGE 和 CONFLICT 的详情
    for v in all_verdicts:
        if v.verdict in ("MERGE", "CONFLICT"):
            logger.info(
                f"[ConsistencyChecker] {v.verdict}: term='{v.term}' | "
                f"unified='{v.unified_definition[:80]}...' | "
                f"reason='{v.reason[:80]}'"
            )

    # ── 步骤 7: 回写 ──
    if all_verdicts:
        all_file_payloads = _apply_arbitration_results(all_file_payloads, all_verdicts)

    logger.info(
        f"[ConsistencyChecker] 一致性检查完成: "
        f"processed {len(all_verdicts)} verdicts, "
        f"{failed_batch_count} batch failures"
    )
    return all_file_payloads


# ============================================================
# 便捷函数：在聚合后的 merged_payload 上直接运行
# ============================================================

async def cross_file_check_on_merged(
    merged_payload: Dict[str, Any],
    per_file_payloads: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """
    在已聚合的 payload 上执行一致性检查的便捷包装。

    适用场景：调用方已经完成了 merge，无法回退到 per-file 阶段，
    但希望修正 merged_payload.termList 中的不一致。

    实现方式：在 per_file_payloads 上运行一致性检查后，
    将 merged_payload.termList 替换为去重后的修正版本。

    Args:
        merged_payload: 聚合后的完整 payload
        per_file_payloads: 原始各文件 payload（用于检测跨文件冲突）

    Returns:
        修正后的 merged_payload
    """
    corrected = await cross_file_consistency_check(per_file_payloads)

    # 收集所有修正后的 term，按 termKeyword 去重
    seen_terms: set = set()
    unified_terms: List[Dict[str, Any]] = []

    for payload in corrected:
        for term in payload.get("termList", []):
            if isinstance(term, dict):
                kw = term.get("termKeyword", "")
            else:
                kw = getattr(term, "termKeyword", "")

            if kw and kw not in seen_terms:
                seen_terms.add(kw)
                if isinstance(term, dict):
                    unified_terms.append(dict(term))
                else:
                    unified_terms.append({
                        "termKeyword": kw,
                        "definition": getattr(term, "definition", ""),
                    })

    merged_payload["termList"] = unified_terms
    return merged_payload
