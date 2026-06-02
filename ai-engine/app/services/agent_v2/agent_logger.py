"""
Agent Session Logger — 每个 Agent 工作流的全量运行日志

以 JSONL 格式记录每个任务的执行过程，便于离线排查 Bug。
每条日志是一个 JSON 对象，包含 timestamp / agent / event_type / data。

日志文件路径：{LOG_DIR}/{project_id}_{session_ts}.jsonl
日志级别控制：通过 logger.level 过滤控制台输出，文件始终全量记录。
"""

from __future__ import annotations

import json
import logging
import os
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

# ============================================================
# 日志存储目录
# ============================================================

LOG_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))),
    "storage",
    "agent_traces",
)

_ART = """
╔══════════════════════════════════════════════════════════╗
║              AGENT 工作流运行日志                          ║
╚══════════════════════════════════════════════════════════╝
"""

console = logging.getLogger("agent_trace")
console.setLevel(logging.DEBUG)


# ============================================================
# 格式化工具
# ============================================================

def _truncate(text: str, max_len: int = 300) -> str:
    """截断长文本并标记长度"""
    if not text:
        return ""
    if len(text) <= max_len:
        return text
    return text[:max_len] + f"\n... [截断: 原始 {len(text)} 字符]"


def _json_safe(obj: Any) -> Any:
    """将对象转换为 JSON 可序列化形式"""
    if hasattr(obj, "model_dump"):
        return obj.model_dump()
    if hasattr(obj, "dict"):
        return obj.dict()
    if isinstance(obj, BaseException):
        return f"{type(obj).__name__}: {str(obj)[:200]}"
    return obj


# ============================================================
# SessionLogger
# ============================================================

class SessionLogger:
    """
    单次 Agent 工作流的运行日志记录器。

    使用方式：
        logger = SessionLogger(project_id="proj_xxx", file_path="App.java")
        logger.log_node_start("planner", {"ast_data": ...})
        logger.log_llm_call("planner", input_tokens=1024, output_tokens=256)
        logger.log_node_end("planner", {"doc_plan": [...]})
        logger.log_routing("route_after_planner", "writer", reason="简单文件跳过 Researcher")
        logger.close()
    """

    def __init__(
        self,
        project_id: str,
        file_path: str = "",
        log_dir: str = LOG_DIR,
    ) -> None:
        self.project_id = project_id
        self.file_path = file_path
        self.session_ts = time.strftime("%Y%m%d_%H%M%S")
        self._start_wall = time.time()
        self._entries: List[Dict[str, Any]] = []
        self._node_timers: Dict[str, float] = {}
        self._node_llm_counts: Dict[str, int] = {}

        # 创建日志目录
        os.makedirs(log_dir, exist_ok=True)

        # 文件名：{project_id}_{file_sanitized}_{session_ts}.jsonl
        file_tag = Path(file_path).stem if file_path else "unknown"
        safe_tag = "".join(c if c.isalnum() or c in "_-" else "_" for c in file_tag)[:40]
        self.log_path = os.path.join(log_dir, f"{project_id}_{safe_tag}_{self.session_ts}.jsonl")

        self._write({"event": "session_start", "project_id": project_id, "file_path": file_path})
        console.info(f"{_ART}")
        console.info(f"📋 Agent 日志文件: {self.log_path}")
        console.info(f"📂 项目: {project_id} | 文件: {file_path}")

    # ── 公共 API ──────────────────────────────────────────────

    def log_node_start(self, node_name: str, input_snapshot: Optional[dict] = None) -> None:
        """记录节点执行开始"""
        self._node_timers[node_name] = time.time()
        if node_name not in self._node_llm_counts:
            self._node_llm_counts[node_name] = 0

        safe_input = self._safe_snapshot(input_snapshot) if input_snapshot else {}
        self._write({
            "event": "node_start",
            "agent": node_name,
            "input": safe_input,
        })
        console.info(f"▶️  [{node_name}] 开始执行")

    def log_node_end(
        self,
        node_name: str,
        output_snapshot: Optional[dict] = None,
        llm_calls: int = 0,
    ) -> None:
        """记录节点执行结束"""
        start = self._node_timers.pop(node_name, self._start_wall)
        elapsed = round(time.time() - start, 3)
        llm_total = self._node_llm_counts.get(node_name, 0)

        safe_output = self._safe_snapshot(output_snapshot) if output_snapshot else {}
        self._write({
            "event": "node_end",
            "agent": node_name,
            "duration_sec": elapsed,
            "llm_calls_in_node": llm_calls,
            "llm_calls_total": llm_total,
            "output": safe_output,
        })
        console.info(f"✅  [{node_name}] 完成 | ⏱ {elapsed}s | 🤖 {llm_calls} 次 LLM 调用")

    def log_llm_call(
        self,
        agent: str,
        model: str = "",
        input_tokens: int = 0,
        output_tokens: int = 0,
        input_preview: str = "",
        output_preview: str = "",
        error: Optional[str] = None,
    ) -> None:
        """记录单次 LLM 调用（含截断预览）"""
        self._node_llm_counts[agent] = self._node_llm_counts.get(agent, 0) + 1

        entry: Dict[str, Any] = {
            "event": "llm_call",
            "agent": agent,
            "model": model,
            "llm_call_index": self._node_llm_counts[agent],
        }

        # 仅在首次或异常时记录详细输入预览（避免日志膨胀）
        if self._node_llm_counts[agent] <= 1:
            entry["input_preview"] = _truncate(input_preview, 500)
        entry["output_preview"] = _truncate(output_preview, 500)

        if input_tokens or output_tokens:
            entry["tokens"] = {"in": input_tokens, "out": output_tokens}
        if error:
            entry["error"] = error

        self._write(entry)
        if error:
            console.warning(f"  ⚠️  [{agent}] LLM 调用失败: {error}")
        else:
            console.info(f"  🤖 [{agent}] LLM 调用 #{self._node_llm_counts[agent]} | "
                         f"in={input_tokens or '?'} out={output_tokens or '?'}")

    def log_routing(
        self,
        route_name: str,
        decision: str,
        reason: str = "",
        state_snapshot: Optional[dict] = None,
    ) -> None:
        """记录条件路由决策"""
        safe_state = self._safe_snapshot(state_snapshot) if state_snapshot else {}
        self._write({
            "event": "routing",
            "route": route_name,
            "decision": decision,
            "reason": reason,
            "state": safe_state,
        })
        console.info(f"  🔀 [{route_name}] → {decision} | {reason[:120]}")

    def log_warning(self, agent: str, message: str, data: Any = None) -> None:
        """记录警告（重试、降级、异常恢复等）"""
        entry: Dict[str, Any] = {
            "event": "warning",
            "agent": agent,
            "message": message,
        }
        if data is not None:
            entry["data"] = _json_safe(data)
        self._write(entry)
        console.warning(f"  ⚠️  [{agent}] {message}")

    def log_summary(self, final_payload: Optional[dict] = None) -> None:
        """任务结束时的汇总统计"""
        total_elapsed = round(time.time() - self._start_wall, 1)
        total_llm = sum(self._node_llm_counts.values())

        extra = {}
        if final_payload:
            extra["chunks"] = len(final_payload.get("chunkList", []))
            extra["summaries"] = len(final_payload.get("summaryList", []))
            extra["faqs"] = len(final_payload.get("faqList", []))
            extra["terms"] = len(final_payload.get("termList", []))

        self._write({
            "event": "session_end",
            "total_duration_sec": total_elapsed,
            "total_llm_calls": total_llm,
            "per_agent_llm_calls": dict(self._node_llm_counts),
            **extra,
        })
        console.info(
            f"🏁 工作流结束 | ⏱ {total_elapsed}s | "
            f"🤖 {total_llm} 次 LLM 调用 | "
            f"📄 {extra.get('chunks', 0)} chunks"
        )

    def close(self) -> None:
        """关闭日志器（写入汇总行）"""
        total = round(time.time() - self._start_wall, 1)
        self._write({"event": "session_close", "total_duration_sec": total})
        console.info(f"💾 Agent 日志已保存: {self.log_path}")

    # ── 内部方法 ──────────────────────────────────────────────

    def _write(self, entry: dict) -> None:
        """写入一条 JSONL 日志"""
        entry["timestamp"] = time.strftime("%Y-%m-%d %H:%M:%S")
        entry["ts_epoch"] = round(time.time(), 3)
        self._entries.append(entry)
        try:
            with open(self.log_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except Exception as e:
            console.warning(f"写入 Agent 日志失败: {e}")

    def _safe_snapshot(self, snapshot: dict) -> dict:
        """将日志中的大字段截断，防止日志文件膨胀"""
        safe = {}
        for key, value in snapshot.items():
            if key in ("ast_data", "global_context"):
                # AST 数据只记录结构元信息
                if isinstance(value, dict):
                    chunk_count = len(value.get("chunks", []))
                    cls_count = len(value.get("classes", []))
                    has_edges = len(value.get("edges", [])) > 0
                    safe[key] = {
                        "_type": "ast_data",
                        "chunks": chunk_count,
                        "classes": cls_count,
                        "has_edges": has_edges,
                    }
                else:
                    safe[key] = f"... ({type(value).__name__})"
            elif key == "draft_content":
                safe[key] = _truncate(str(value), 200)
            elif key == "retrieved_contexts":
                safe[key] = f"[{len(value) if isinstance(value, list) else 0} 条上下文]"
            elif key == "doc_plan":
                if isinstance(value, list):
                    safe[key] = f"[{len(value)} 条大纲计划]"
                else:
                    safe[key] = value
            elif key == "final_payload":
                if isinstance(value, dict):
                    safe[key] = {
                        "status": value.get("status", "?"),
                        "chunks": len(value.get("chunkList", [])),
                        "summaries": len(value.get("summaryList", [])),
                        "faqs": len(value.get("faqList", [])),
                    }
                else:
                    safe[key] = value
            elif key == "qa_feedback":
                safe[key] = _truncate(str(value), 150)
            elif isinstance(value, str):
                safe[key] = _truncate(value, 100)
            elif isinstance(value, (list, dict)):
                safe[key] = f"... ({type(value).__name__}, len={len(value)})"
            else:
                safe[key] = value
        return safe


# ============================================================
# 模块级全局状态：当前 session
# ============================================================

_current_logger: Optional[SessionLogger] = None


def init_session_logger(
    project_id: str,
    file_path: str = "",
    log_dir: str = LOG_DIR,
) -> SessionLogger:
    """初始化当前任务的 SessionLogger（单例模式）"""
    global _current_logger
    _current_logger = SessionLogger(project_id, file_path, log_dir)
    return _current_logger


def get_session_logger() -> Optional[SessionLogger]:
    """获取当前任务的 SessionLogger"""
    return _current_logger


def clear_session_logger() -> None:
    """清除当前 SessionLogger"""
    global _current_logger
    if _current_logger is not None:
        _current_logger.close()
    _current_logger = None
