"""
语义代码切分器 - 主编排器

统一入口，协调：
  1. 文件发现与语言检测
  2. Tree-sitter 解析器实例化（通过 ParserFactory）
  3. AST 遍历与 CodeChunk 生成
  4. 可选：依赖图构建
  5. 多进程并行解析支持
"""

from __future__ import annotations

import logging
import os
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Dict, Generator, List, Optional, Set, Tuple

from .base_parser import BaseLanguageParser, ParserFactory
from .models import (
    ChunkType,
    ClassInfo,
    CodeChunk,
    DependencyEdge,
    EdgeType,
    FileInfo,
    NodeType,
    ParsedProject,
)

logger = logging.getLogger(__name__)

IGNORE_DIRS: Set[str] = {
    "node_modules",
    "target",
    "build",
    "dist",
    ".git",
    "__pycache__",
    "venv",
    ".venv",
    ".next",
    "vendor",
    "third_party",
}

MAX_FILE_SIZE = 500 * 1024

_BLOCK_SPLIT_THRESHOLD = 150
"""单体方法超过此行数触发块级拆分 (Block-level Splitting)"""


class SemanticChunker:
    """
    多语言语义代码切分器
    
    使用方式：
        chunker = SemanticChunker()
        result = chunker.analyze_project("/path/to/project")
        
        # 访问结果
        for chunk in result.chunks:
            print(chunk.symbol_name, chunk.node_type)
            
        for edge in result.edges:
            print(f"{edge.source} --[{edge.edge_type}]--> {edge.target}")
    
    设计原则：
    - 鲁棒性：单个文件解析失败不影响整体流程
    - 性能：支持多进程并行解析
    - 可扩展：新增语言只需注册 Parser + 扩展名映射
    """

    def __init__(
        self,
        enable_graph: bool = True,
        max_workers: int = 1,
        max_files: int = 500,
        max_chunk_chars: int = 4000,
        max_chunk_lines: int = 200,
    ):
        """
        Args:
            enable_graph: 是否构建依赖图
            max_workers: 并行工作进程数（1=单进程）
            max_files: 最大处理文件数
            max_chunk_chars: 单个 Chunk 最大字符数
            max_chunk_lines: 单个 Chunk 最大行数
        """
        self.enable_graph = enable_graph
        self.max_workers = max_workers
        self.max_files = max_files
        self.max_chunk_chars = max_chunk_chars
        self.max_chunk_lines = max_chunk_lines

        self._parser_cache: Dict[str, Any] = {}

    def analyze_project(self, project_path: str) -> ParsedProject:
        """
        分析整个项目，返回完整的 ParsedProject 结果
        
        Args:
            project_path: 项目根目录路径
            
        Returns:
            ParsedProject 包含所有 chunks、files、edges 和统计信息
        """
        project_path = Path(project_path).resolve()
        if not project_path.is_dir():
            raise NotADirectoryError(f"项目路径不存在或不是目录: {project_path}")

        logger.info(
            f"[SemanticChunker] 开始分析项目: {project_path} "
            f"(workers={self.max_workers}, graph={self.enable_graph})"
        )

        source_files = self._discover_source_files(project_path)
        logger.info(f"[SemanticChunker] 发现 {len(source_files)} 个源码文件")

        all_chunks: List[CodeChunk] = []
        all_files: List[FileInfo] = []
        all_edges: List[DependencyEdge] = []

        stats = {
            "by_language": {},
            "by_node_type": {},
            "files_processed": 0,
            "files_failed": 0,
            "total_chunks": 0,
        }

        if self.max_workers > 1 and len(source_files) > 10:
            chunks, files, edges, file_stats = self._parse_parallel(
                str(project_path), source_files
            )
        else:
            chunks, files, edges, file_stats = self._parse_sequential(
                source_files
            )

        all_chunks.extend(chunks)
        all_files.extend(files)
        all_edges.extend(edges)

        for lang, count in file_stats.get("by_language", {}).items():
            stats["by_language"][lang] = (
                stats["by_language"].get(lang, 0) + count
            )
        for nt, count in file_stats.get("by_node_type", {}).items():
            stats["by_node_type"][nt] = stats["by_node_type"].get(nt, 0) + count
        stats["files_processed"] = file_stats.get("files_processed", 0)
        stats["files_failed"] = file_stats.get("files_failed", 0)
        stats["total_chunks"] = len(all_chunks)

        if self.enable_graph:
            cross_file_edges = self._build_cross_file_import_edges(all_files)
            all_edges.extend(cross_file_edges)

        result = ParsedProject(
            project_path=str(project_path),
            chunks=all_chunks,
            files=all_files,
            edges=all_edges,
            stats=stats,
        )

        logger.info(
            f"[SemanticChunker] 分析完成: "
            f"{stats['files_processed']} 文件, "
            f"{len(all_chunks)} Chunks, "
            f"{len(all_edges)} Edges"
        )

        return result

    def analyze_file(self, file_path: str) -> Tuple[List[CodeChunk], FileInfo]:
        """
        分析单个文件
        
        Args:
            file_path: 源码文件路径
            
        Returns:
            (chunks, file_info) 元组
        """
        path = Path(file_path)
        ext = path.suffix.lower()
        language = ParserFactory.find_by_extension(ext)

        if not language:
            return [], FileInfo(file_path=str(path), language="unknown")

        parser_instance = self._get_parser(language)
        if not parser_instance:
            return [], FileInfo(file_path=str(path), language=language or "")

        try:
            with open(path, "rb") as f:
                source_bytes = f.read()

            if len(source_bytes) > MAX_FILE_SIZE:
                logger.debug(f"文件过大，跳过: {file_path}")
                return [], FileInfo(file_path=str(path), language=language)

            source_str = source_bytes.decode("utf-8", errors="ignore")
            root_node = parser_instance.safe_parse(source_bytes)

            if not root_node:
                return [], FileInfo(file_path=str(path), language=language)

            imports = parser_instance.extract_imports(root_node, source_bytes)
            classes = parser_instance.extract_classes(root_node, source_bytes, source_str)
            top_level_methods = []
            for cls_info in classes:
                cls_ast = cls_info.get("ast_node")
                if cls_ast:
                    cls_methods = parser_instance.extract_methods(
                        root_node, source_bytes, source_str, class_node=cls_ast
                    )
                    cls_info["method_names"] = [m["name"] for m in cls_methods]
                    top_level_methods.extend(cls_methods)

            all_methods = parser_instance.extract_methods(
                root_node, source_bytes, source_str
            )
            class_method_lines = set()
            for cls_info in classes:
                cls_start = cls_info.get("start_line", 0)
                cls_end = cls_info.get("end_line", 0)
                for line in range(cls_start, cls_end + 1):
                    class_method_lines.add(line)

            for m in all_methods:
                meth_start = m.get("start_line", 0)
                if meth_start not in class_method_lines:
                    top_level_methods.append(m)

            methods = top_level_methods

            file_info = FileInfo(
                file_path=str(path),
                language=language,
                total_lines=len(source_str.split("\n")),
                imports=imports,
                classes=[ClassInfo(**{k: v for k, v in cls_info.items() if k != "ast_node"}) for cls_info in classes],
                functions=[m["name"] for m in methods if m.get("node_type") == NodeType.FUNCTION.value],
            )

            chunks = self._generate_chunks(
                file_info=file_info,
                classes_raw=classes,
                methods_raw=methods,
                source_str=source_str,
            )

            return chunks, file_info

        except Exception as e:
            logger.error(f"分析文件失败 [{file_path}]: {e}", exc_info=True)
            return [], FileInfo(file_path=str(path), language=language or "unknown")

    def _discover_source_files(self, project_path: Path) -> List[Path]:
        """扫描项目目录，返回所有支持的源码文件列表"""
        source_files: List[Path] = []
        supported_exts = ParserFactory.supported_extensions()

        for ext in supported_exts:
            source_files.extend(project_path.rglob(f"*{ext}"))

        source_files = [
            f
            for f in source_files
            if not any(ignored in f.parts for ignored in IGNORE_DIRS)
        ]

        if len(source_files) > self.max_files:
            logger.warning(
                f"文件数量超限 ({len(source_files)} > {self.max_files})，截断处理"
            )
            source_files = source_files[: self.max_files]

        return sorted(set(source_files))

    def _parse_sequential(
        self, source_files: List[Path]
    ) -> Tuple[List[CodeChunk], List[FileInfo], List[DependencyEdge], Dict]:
        """单进程顺序解析"""
        chunks: List[CodeChunk] = []
        files: List[FileInfo] = []
        edges: List[DependencyEdge] = []
        stats = {"by_language": {}, "by_node_type": {}, "files_processed": 0, "files_failed": 0}

        for i, fpath in enumerate(source_files, 1):
            try:
                fchunks, finfo = self.analyze_file(str(fpath))
                if fchunks:
                    chunks.extend(fchunks)
                    files.append(finfo)
                    stats["files_processed"] += 1

                    lang = finfo.language
                    stats["by_language"][lang] = stats["by_language"].get(lang, 0) + len(fchunks)

                    for c in fchunks:
                        nt = c.node_type.value if hasattr(c.node_type, "value") else str(c.node_type)
                        stats["by_node_type"][nt] = stats["by_node_type"].get(nt, 0) + 1
                else:
                    stats["files_failed"] += 1

                if i % 50 == 0:
                    logger.info(f"[Sequential] 进度: {i}/{len(source_files)}")
            except Exception as e:
                logger.error(f"解析异常 [{fpath}]: {e}")
                stats["files_failed"] += 1

        if self.enable_graph:
            edges = self._build_intra_file_edges(chunks, files)

        return chunks, files, edges, stats

    def _parse_parallel(
        self, project_path: str, source_files: List[Path]
    ) -> Tuple[List[CodeChunk], List[FileInfo], List[DependencyEdge], Dict]:
        """多进程并行解析"""
        file_paths = [str(p) for p in source_files]
        results = []

        with ProcessPoolExecutor(max_workers=self.max_workers) as executor:
            futures = {
                executor.submit(_worker_analyze_file, fp): fp for fp in file_paths
            }
            for future in as_completed(futures):
                try:
                    results.append(future.result())
                except Exception as e:
                    fp = futures[future]
                    logger.error(f"并行解析失败 [{fp}]: {e}")

        chunks: List[CodeChunk] = []
        files: List[FileInfo] = []
        stats = {"by_language": {}, "by_node_type": {}, "files_processed": 0, "files_failed": 0}

        for fchunks, finfo in results:
            if fchunks:
                chunks.extend(fchunks)
                files.append(finfo)
                stats["files_processed"] += 1
                lang = finfo.language
                stats["by_language"][lang] = stats["by_language"].get(lang, 0) + len(fchunks)
                for c in fchunks:
                    nt = c.node_type.value if hasattr(c.node_type, "value") else str(c.node_type)
                    stats["by_node_type"][nt] = stats["by_node_type"].get(nt, 0) + 1
            else:
                stats["files_failed"] += 1

        edges = []
        if self.enable_graph:
            edges = self._build_intra_file_edges(chunks, files)

        return chunks, files, edges, stats

    def _generate_chunks(
        self,
        file_info: FileInfo,
        classes_raw: List[Dict[str, Any]],
        methods_raw: List[Dict[str, Any]],
        source_str: str,
    ) -> List[CodeChunk]:
        """
        从解析结果生成标准化的 CodeChunk 列表
        
        每个 Chunk 必须是逻辑完整单元，包含上下文头部注释。
        """
        chunks: List[CodeChunk] = []
        counter = 1

        for cls_raw in classes_raw:
            skeleton_src = cls_raw.get("skeleton_source", "")
            if not skeleton_src:
                continue

            context_header = self._build_context_header(
                file_path=file_info.file_path,
                class_name=cls_raw["name"],
                type_label="CLASS_SKELETON",
            )

            chunk_id = CodeChunk.build_id(
                file_info.file_path, f"{cls_raw['name']}_skeleton", 1, 1
            )

            chunk = CodeChunk(
                chunk_id=chunk_id,
                file_path=file_info.file_path,
                code_content=f"{context_header}\n{skeleton_src}",
                symbol_name=cls_raw["name"],
                node_type=NodeType(cls_raw.get("node_type", NodeType.CLASS.value)),
                start_line=cls_raw.get("start_line", 0),
                end_line=cls_raw.get("end_line", 0),
                language=file_info.language,
                chunk_type=ChunkType.CLASS_SKELETON,
                class_name=None,
                metadata={
                    **{
                        k: v
                        for k, v in cls_raw.items()
                        if k not in ("ast_node", "skeleton_source")
                    },
                    "imports": file_info.imports[:10],
                },
            )
            chunks.append(chunk)
            counter += 1

        method_class_map: Dict[str, str] = {}
        for cls_raw in classes_raw:
            for mn in cls_raw.get("method_names", []):
                method_class_map[mn] = cls_raw["name"]

        for meth_raw in methods_raw:
            src = meth_raw.get("source_code", "")
            if not src.strip():
                continue

            effective_cls = method_class_map.get(meth_raw["name"])
            if not effective_cls:
                for cls_raw in classes_raw:
                    cls_start = cls_raw.get("start_line", 0)
                    cls_end = cls_raw.get("end_line", 0)
                    meth_start = meth_raw.get("start_line", 0)
                    if cls_start <= meth_start <= cls_end:
                        effective_cls = cls_raw["name"]
                        break

            if not effective_cls:
                effective_cls = None

            char_count = len(src)
            line_count = len(src.split("\n"))
            part_number = "1"

            if char_count > self.max_chunk_chars or line_count > self.max_chunk_lines:
                sub_chunks = self._split_large_method(meth_raw, source_str)
                for idx, sub in enumerate(sub_chunks):
                    part_number = f"{idx + 1}/{len(sub_chunks)}"
                    chunk = self._create_method_chunk(
                        file_info=file_info,
                        meth_raw=meth_raw,
                        class_name=effective_cls,
                        source=sub["source"],
                        start_line=sub["start_line"],
                        end_line=sub["end_line"],
                        counter=counter,
                        part_number=part_number,
                        chunk_type=(
                            ChunkType.METHOD_SIGNATURE
                            if idx == 0
                            else ChunkType.METHOD_BODY_PART
                        ),
                        parent_symbol=meth_raw.get("name", ""),
                    )
                    chunks.append(chunk)
                    counter += 1
            else:
                chunk = self._create_method_chunk(
                    file_info=file_info,
                    meth_raw=meth_raw,
                    class_name=effective_cls,
                    source=src,
                    start_line=meth_raw.get("start_line", 0),
                    end_line=meth_raw.get("end_line", 0),
                    counter=counter,
                    part_number="1",
                    chunk_type=ChunkType.METHOD_COMPLETE,
                )
                chunks.append(chunk)
                counter += 1

        return chunks

    def _create_method_chunk(
        self,
        file_info: FileInfo,
        meth_raw: Dict[str, Any],
        class_name: str,
        source: str,
        start_line: int,
        end_line: int,
        counter: int,
        part_number: str,
        chunk_type: ChunkType,
        parent_symbol: Optional[str] = None,
    ) -> CodeChunk:
        context_header = self._build_context_header(
            file_path=file_info.file_path,
            class_name=class_name,
            method_name=meth_raw.get("name", ""),
            type_label=chunk_type.value,
            part_number=part_number,
        )

        base_id = f"{class_name}_{meth_raw['name']}" if class_name else meth_raw["name"]
        chunk_id = CodeChunk.build_id(file_info.file_path, base_id, start_line, end_line)

        node_type_val = meth_raw.get("node_type", NodeType.METHOD.value)
        try:
            node_type = NodeType(node_type_val)
        except ValueError:
            node_type = NodeType.METHOD

        doc_comment = meth_raw.get("doc_comment")
        full_source = f"{context_header}\n{source}"
        if doc_comment:
            full_source = f"{doc_comment}\n{full_source}"

        metadata: Dict[str, Any] = {
            "part_number": part_number,
        }
        if parent_symbol:
            metadata["parent_symbol"] = parent_symbol
        metadata.update({
            k: v
            for k, v in meth_raw.items()
            if k not in ("source_code", "ast_node", "doc_comment", "calls")
        })

        return CodeChunk(
            chunk_id=chunk_id,
            file_path=file_info.file_path,
            code_content=full_source,
            symbol_name=meth_raw.get("name", ""),
            node_type=node_type,
            start_line=start_line,
            end_line=end_line,
            language=file_info.language,
            chunk_type=chunk_type,
            class_name=class_name,
            modifiers=meth_raw.get("modifiers", []),
            parameters=meth_raw.get("parameters", []),
            return_type=meth_raw.get("return_type", ""),
            calls=meth_raw.get("calls", []),
            imports=file_info.imports[:10],
            doc_comment=doc_comment,
            metadata=metadata,
        )

    def _split_large_method(
        self, meth_raw: Dict[str, Any], source_str: str
    ) -> List[Dict[str, Any]]:
        """
        将超长单体方法按控制流边界拆分为逻辑独立的子块 (Block-level Splitting)。

        拆分策略：
        1. 提取方法签名（方法名、参数、修饰符，到 '{' 为止）
        2. 扫描方法体，通过括号深度检测顶级的 if/else/try/catch/for/while 块
        3. 在每个顶级控制流语句的起始处切分，确保子块逻辑完整

        Args:
            meth_raw: 原始方法解析数据
            source_str: 文件完整源码字符串

        Returns:
            子块列表，每项含 source / start_line / end_line
        """
        src = meth_raw.get("source_code", "")
        lines = src.split("\n")
        total = len(lines)
        if total <= _BLOCK_SPLIT_THRESHOLD:
            return []

        # ── 1. 提取方法签名 ──
        sig_end = 0
        brace_depth = 0
        for i, line in enumerate(lines):
            sig_end = i + 1
            brace_depth += line.count("{") - line.count("}")
            if brace_depth == 1 and "{" in line:
                break
            if i >= 7:
                break
        signature_lines = lines[:sig_end]
        body_start = sig_end

        # ── 2. 扫描方法体，定位顶级控制流边界 ──
        _BLOCK_KEYWORDS = ("if", "else", "for", "while", "do",
                           "try", "catch", "finally", "switch", "case")

        split_points: list[int] = []
        current_depth = 0
        for ch in "".join(lines[:sig_end]):
            if ch == "{": current_depth += 1
            elif ch == "}": current_depth -= 1
        original_depth = current_depth

        in_comment_block = False
        for i in range(body_start, total):
            line = lines[i]
            stripped = line.strip()
            if not stripped:
                continue
            if stripped.startswith("/*"):
                in_comment_block = True
                continue
            if in_comment_block:
                if "*/" in stripped:
                    in_comment_block = False
                continue
            if stripped.startswith("//") or stripped.startswith("*"):
                continue

            open_b = stripped.count("{") - stripped.count("}")
            new_depth = current_depth + open_b
            is_top_level = (current_depth == original_depth
                            and open_b > 0
                            and new_depth == current_depth + 1)
            if is_top_level:
                first_word = stripped.split()[0].rstrip("({:") if stripped.split() else ""
                if first_word in _BLOCK_KEYWORDS:
                    split_points.append(i)
            current_depth = new_depth

        # ── 3. 兜底：无充足边界时均匀切分 ──
        if len(split_points) < 2:
            step = total // 3
            split_points = list(range(step, total - 5, step))

        split_points = sorted(set(split_points))
        min_offset = max(3, int(total * 0.05))
        split_points = [p for p in split_points
                        if min_offset <= p < total - min_offset]

        meth_start = meth_raw.get("start_line", 0)
        parts: list[dict] = []

        # 首块：签名
        parts.append({
            "source": "\n".join(signature_lines),
            "start_line": meth_start,
            "end_line": meth_start + sig_end - 1,
        })

        prev = sig_end
        for sp in split_points:
            if sp <= prev:
                continue
            seg = lines[prev:sp]
            if seg:
                parts.append({
                    "source": "\n".join(seg),
                    "start_line": meth_start + prev,
                    "end_line": meth_start + sp - 1,
                })
            prev = sp
        if prev < total:
            tail = lines[prev:]
            if tail:
                parts.append({
                    "source": "\n".join(tail),
                    "start_line": meth_start + prev,
                    "end_line": meth_start + total - 1,
                })

        # ── 4. 子块递归兜底 ──
        final_parts: list[dict] = []
        for p in parts:
            plines = p["source"].split("\n")
            if len(plines) > _BLOCK_SPLIT_THRESHOLD:
                sub_step = len(plines) // 3
                sp_prev = 0
                for sp2 in range(sub_step, len(plines), sub_step):
                    seg = plines[sp_prev:sp2]
                    if seg:
                        final_parts.append({
                            "source": "\n".join(seg),
                            "start_line": p["start_line"] + sp_prev,
                            "end_line": p["start_line"] + sp2 - 1,
                        })
                    sp_prev = sp2
                if sp_prev < len(plines):
                    final_parts.append({
                        "source": "\n".join(plines[sp_prev:]),
                        "start_line": p["start_line"] + sp_prev,
                        "end_line": p["end_line"],
                    })
            else:
                final_parts.append(p)
        return final_parts

    @staticmethod
    def _build_context_header(
        file_path: str,
        class_name: str = "",
        method_name: str = "",
        type_label: str = "METHOD_COMPLETE",
        part_number: str = "1",
    ) -> str:
        """构建防止向量数据库'失忆'的上下文头部"""
        header_lines = [
            f"// File: {file_path}",
        ]
        if class_name:
            header_lines.append(f"// Class: {class_name}")
        if method_name:
            header_lines.append(f"// Method/Func: {method_name}")
        header_lines.extend([
            f"// Type: {type_label}",
            f"// Part: {part_number}",
            "// ==========================================",
        ])
        return "\n".join(header_lines)

    def _build_intra_file_edges(
        self, chunks: List[CodeChunk], files: List[FileInfo]
    ) -> List[DependencyEdge]:
        """构建文件内依赖边（Call / Contains 关系）"""
        edges: List[DependencyEdge] = []

        symbol_index: Dict[str, CodeChunk] = {}
        for c in chunks:
            key = f"{c.file_path}#{c.symbol_name}"
            if c.symbol_name:
                symbol_index[key.lower()] = c

        for chunk in chunks:
            chunk_key = f"{chunk.file_path}#{chunk.symbol_name}".lower()

            for call_name in chunk.calls:
                target_key_candidates = [
                    f"{chunk.file_path}#{call_name}".lower(),
                    call_name.lower(),
                ]

                matched = False
                for tk in target_key_candidates:
                    if tk in symbol_index:
                        target = symbol_index[tk]
                        edge = DependencyEdge(
                            source_id=chunk.chunk_id,
                            target_id=target.chunk_id,
                            edge_type=EdgeType.CALLS,
                            metadata={"call_name": call_name},
                        )
                        edges.append(edge)
                        matched = True
                        break

                if not matched:
                    edge = DependencyEdge(
                        source_id=chunk.chunk_id,
                        target_id=call_name,
                        edge_type=EdgeType.REFERENCES,
                        metadata={"call_name": call_name, "resolved": False},
                    )
                    edges.append(edge)

            if chunk.class_name:
                class_candidates = [c for c in chunks if c.file_path == chunk.file_path and c.symbol_name == chunk.class_name and c.chunk_type == ChunkType.CLASS_SKELETON]
                if class_candidates:
                    edge = DependencyEdge(
                        source_id=class_candidates[0].chunk_id,
                        target_id=chunk.chunk_id,
                        edge_type=EdgeType.CONTAINS,
                    )
                    edges.append(edge)

        for finfo in files:
            for cls in finfo.classes:
                if cls.extends:
                    parent_candidates = [c for c in chunks if c.file_path == finfo.file_path and c.symbol_name == cls.extends]
                    cls_chunk = next((c for c in chunks if c.file_path == finfo.file_path and c.symbol_name == cls.name and c.chunk_type == ChunkType.CLASS_SKELETON), None)
                    if parent_candidates and cls_chunk:
                        edge = DependencyEdge(
                            source_id=cls_chunk.chunk_id,
                            target_id=parent_candidates[0].chunk_id,
                            edge_type=EdgeType.INHERITS,
                            metadata={"base_class": cls.extends},
                        )
                        edges.append(edge)

                for iface in cls.implements:
                    iface_candidates = [c for c in chunks if c.file_path == finfo.file_path and c.symbol_name == iface]
                    if iface_candidates and cls_chunk:
                        edge = DependencyEdge(
                            source_id=cls_chunk.chunk_id,
                            target_id=iface_candidates[0].chunk_id,
                            edge_type=EdgeType.IMPLEMENTS,
                            metadata={"interface": iface},
                        )
                        edges.append(edge)

        return edges

    def _build_cross_file_import_edges(self, files: List[FileInfo]) -> List[DependencyEdge]:
        """跨文件 Import 边关系"""
        edges: List[DependencyEdge] = []

        file_symbol_map: Dict[str, str] = {}
        for finfo in files:
            for cls in finfo.classes:
                file_symbol_map[cls.name.lower()] = finfo.file_path

        for finfo in files:
            for imp in finfo.imports:
                imp_symbols = self._extract_import_symbols(imp)
                for sym in imp_symbols:
                    sym_lower = sym.split(".")[-1].lower()
                    target_file = file_symbol_map.get(sym_lower)
                    if target_file and target_file != finfo.file_path:
                        edge = DependencyEdge(
                            source_id=finfo.file_path,
                            target_id=target_file,
                            edge_type=EdgeType.IMPORTS,
                            weight=0.5,
                            metadata={"import_statement": imp, "symbol": sym},
                        )
                        edges.append(edge)

        return edges

    @staticmethod
    def _extract_import_symbols(import_stmt: str) -> List[str]:
        """从导入语句中提取符号名称"""
        symbols: List[str] = []
        import_stmt = import_stmt.strip().rstrip(";").strip()

        if import_stmt.startswith("import "):
            rest = import_stmt[7:].strip().rstrip(";").strip()
            if " from " in rest:
                parts = rest.split(" from ")
                if len(parts) >= 1:
                    imported = parts[0].strip()
                    for s in imported.split(","):
                        s = s.strip().strip("{}()[]")
                        if s and not s.startswith("*"):
                            symbols.append(s)
            else:
                for part in rest.split(","):
                    p = part.strip().strip(";{}()[] ")
                    if p and not p.startswith("*"):
                        symbols.append(p)
        elif "require(" in import_stmt:
            start = import_stmt.find("require(") + 8
            end = import_stmt.find(")", start)
            if end > start:
                module = import_stmt[start:end].strip().strip("'\"")
                if module:
                    symbols.append(module.split("/")[-1])

        return symbols

    def _get_parser(self, language: str) -> Optional[BaseLanguageParser]:
        """获取或创建指定语言的解析器实例（带缓存）"""
        if language in self._parser_cache:
            return self._parser_cache[language]

        ts_parser = None

        try:
            import tree_sitter

            lang_map = {
                "java": "tree_sitter_java",
                "python": "tree_sitter_python",
                "javascript": "tree_sitter_javascript",
                "go": "tree_sitter_go",
            }

            lang_module_name = lang_map.get(language)
            if lang_module_name:
                lang_mod = __import__(lang_module_name)
                raw_lang = getattr(lang_mod, "language", None) or getattr(lang_mod, "Language", None)
                if callable(raw_lang):
                    raw_lang = raw_lang()
                if not isinstance(raw_lang, tree_sitter.Language):
                    raw_lang = tree_sitter.Language(raw_lang)
                ts_parser = tree_sitter.Parser(raw_lang)

            if not ts_parser:
                ts_parser = tree_sitter.Parser()

            instance = ParserFactory.create(language, ts_parser)
            self._parser_cache[language] = instance
            return instance
        except ImportError:
            pass
        except Exception as e:
            logger.warning(f"原生 tree-sitter 初始化失败 [{language}]: {e}")

        try:
            from tree_sitter_languages import get_parser
            ts_parser = get_parser(language)
            instance = ParserFactory.create(language, ts_parser)
            self._parser_cache[language] = instance
            return instance
        except ImportError:
            pass
        except Exception as e:
            logger.warning(f"tree_sitter_languages 初始化失败 [{language}]: {e}")

        logger.error(f"无法初始化 {language} 解析器: 无可用的 tree-sitter 后端")
        return None

    def stream_chunks(
        self, project_path: str, batch_size: int = 50
    ) -> Generator[List[CodeChunk], None, Dict[str, Any]]:
        """
        流式批量处理项目，每 batch_size 个文件的 chunks yield 一批
        
        Args:
            project_path: 项目根目录
            batch_size: 每批大小
            
        Yields:
            List[CodeChunk]: 一批代码块
        """
        project_path = Path(project_path).resolve()
        source_files = self._discover_source_files(project_path)

        batch: List[CodeChunk] = []
        stats = {"files_processed": 0, "files_failed": 0, "total_yielded": 0}

        for fpath in source_files:
            try:
                chunks, _finfo = self.analyze_file(str(fpath))
                if chunks:
                    batch.extend(chunks)
                    stats["files_processed"] += 1
                else:
                    stats["files_failed"] += 1
            except Exception:
                stats["files_failed"] += 1

            if len(batch) >= batch_size:
                yield batch
                stats["total_yielded"] += len(batch)
                batch = []

        if batch:
            yield batch
            stats["total_yielded"] += len(batch)

        return stats


def _worker_analyze_file(file_path: str) -> Tuple[List[CodeChunk], FileInfo]:
    """
    工作进程入口函数（用于多进程并行解析）
    
    注意：每个 worker 进程独立创建自己的 SemanticChunker 实例，
    因为 tree-sitter.Parser 不能跨进程共享。
    """
    chunker = SemanticChunker(enable_graph=False, max_workers=1)
    return chunker.analyze_file(file_path)
