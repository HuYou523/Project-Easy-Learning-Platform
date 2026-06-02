"""
Go 语言解析器适配器

支持特性：
  - struct / interface / type alias 提取
  - func / method（含 receiver）提取
  - import block 解析
  - 调用关系收集
"""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

from .base_parser import BaseLanguageParser
from .models import NodeType

logger = logging.getLogger(__name__)


class GoParser(BaseLanguageParser):
    """Go 语言 Tree-sitter 解析器"""

    def get_language_name(self) -> str:
        return "go"

    def get_supported_extensions(self) -> List[str]:
        return [".go"]

    def get_class_node_types(self) -> List[str]:
        return [
            "type_declaration",
            "type_spec",
        ]

    def get_method_node_types(self) -> List[str]:
        return [
            "function_declaration",
            "method_declaration",
        ]

    def get_call_node_types(self) -> List[str]:
        return ["call_expression"]

    def extract_classes(
        self,
        root_node: Any,
        source_bytes: bytes,
        source_str: str,
    ) -> List[Dict[str, Any]]:
        classes = []

        def _find(node: Any):
            if node.type == "type_declaration":
                for child in node.children:
                    if child.type == "type_spec":
                        info = self._extract_type_info(child, source_bytes, source_str)
                        if info:
                            info["ast_node"] = child
                            classes.append(info)
            for child in getattr(node, "children", []):
                _find(child)

        _find(root_node)
        return classes

    def _extract_type_info(
        self,
        type_spec: Any,
        source_bytes: bytes,
        source_str: str,
    ) -> Optional[Dict[str, Any]]:
        try:
            name = ""
            type_kind = ""
            fields = []
            body_node = None

            for child in type_spec.children:
                ctype = child.type
                if ctype == "identifier":
                    name = self.extract_text_by_byte(child, source_bytes)
                elif child.type in (
                    "struct_type",
                    "interface_type",
                    "pointer_type",
                    "slice_type",
                    "qualified_type",
                ):
                    type_kind = ctype
                    body_node = child
                    if ctype in ("struct_type", "interface_type"):
                        fields = self._extract_struct_fields(child, source_bytes)

            start_line = type_spec.start_point[0] + 1
            end_line = type_spec.end_point[0] + 1

            node_type_map = {
                "struct_type": NodeType.CLASS.value,
                "interface_type": NodeType.INTERFACE.value,
            }

            lines = source_str.split("\n")
            decl_line = lines[start_line - 1] if start_line <= len(lines) else ""

            skeleton_parts = [decl_line]
            for f in fields[:10]:
                skeleton_parts.append(f"\t{f.get('declaration', '')}")

            return {
                "name": name,
                "node_type": node_type_map.get(type_kind, NodeType.CLASS.value),
                "start_line": start_line,
                "end_line": end_line,
                "modifiers": [],
                "extends": None,
                "implements": [],
                "fields": fields,
                "method_names": [],
                "skeleton_source": "\n".join(skeleton_parts),
            }
        except Exception as e:
            logger.debug(f"[Go] 提取类型信息失败: {e}")
            return None

    def _extract_struct_fields(
        self, body_node: Any, source_bytes: bytes
    ) -> List[Dict]:
        fields = []
        for child in body_node.children:
            if child.type == "field_declaration_list":
                for field_decl in child.children:
                    if field_decl.type == "field_declaration":
                        text = (
                            self.extract_text_by_byte(field_decl, source_bytes)
                            .strip()
                            .rstrip("\n")
                        )
                        var_names = []
                        field_type = ""
                        for sub in field_decl.children:
                            if sub.type == "identifier":
                                var_names.append(
                                    self.extract_text_by_byte(sub, source_bytes)
                                )
                            elif sub.type == "type_identifier":
                                field_type = self.extract_text_by_byte(
                                    sub, source_bytes
                                )
                        for vn in var_names:
                            fields.append({
                                "type": field_type,
                                "name": vn,
                                "declaration": text,
                                "line": field_decl.start_point[0] + 1,
                            })
        return fields

    def extract_methods(
        self,
        root_node: Any,
        source_bytes: bytes,
        source_str: str,
        class_node: Optional[Any] = None,
    ) -> List[Dict[str, Any]]:
        methods = []
        search_root = class_node or root_node
        src_lines = source_str.split("\n")

        def _get_doc_comment(node: Any) -> Optional[str]:
            parent = getattr(node, "parent", None)
            if not parent:
                return None
            children = getattr(parent, "children", [])
            idx = -1
            for i, c in enumerate(children):
                if c is node:
                    idx = i
                    break
            if idx <= 0:
                return None
            prev = children[idx - 1]
            if prev.type == "comment":
                return self.extract_text_by_byte(prev, source_bytes)
            return None

        def _find(node: Any):
            if node.type in ("function_declaration", "method_declaration"):
                try:
                    info = self._extract_func_detail(
                        node, source_bytes, src_lines
                    )
                    if info:
                        doc = _get_doc_comment(node)
                        if doc:
                            info["doc_comment"] = doc
                        info["ast_node"] = node
                        methods.append(info)
                except Exception as e:
                    logger.debug(f"[Go] 提取函数失败: {e}")
            for child in getattr(node, "children", []):
                _find(child)

        _find(search_root)
        return methods

    def _extract_func_detail(
        self,
        func_node: Any,
        source_bytes: bytes,
        src_lines: List[str],
    ) -> Optional[Dict[str, Any]]:
        try:
            name = ""
            params = []
            return_type = ""
            receiver = ""
            is_method = func_node.type == "method_declaration"

            for child in func_node.children:
                ctype = child.type
                if ctype == "identifier":
                    name = self.extract_text_by_byte(child, source_bytes)
                elif ctype == "parameters":
                    params = self._extract_params(child, source_bytes)
                elif ctype == "result":
                    return_type = self.extract_text_by_byte(
                        child, source_bytes
                    ).strip()
                elif ctype == "receiver":
                    receiver = self.extract_text_by_byte(
                        child, source_bytes
                    ).strip()

            start_line = func_node.start_point[0] + 1
            end_line = func_node.end_point[0] + 1

            method_src = "\n".join(src_lines[start_line - 1 : end_line])
            calls = self.extract_calls_from_node(func_node, source_bytes)

            modifiers = [f"({receiver})"] if receiver else []

            return {
                "name": name,
                "node_type": NodeType.METHOD.value if is_method else NodeType.FUNCTION.value,
                "start_line": start_line,
                "end_line": end_line,
                "modifiers": modifiers,
                "parameters": params,
                "return_type": return_type or "",
                "calls": calls,
                "doc_comment": None,
                "source_code": method_src,
            }
        except Exception as e:
            logger.debug(f"[Go] 函数详情异常: {e}")
            return None

    def _extract_params(self, params_node: Any, source_bytes: bytes) -> List[str]:
        params = []
        for child in params_node.children:
            if child.type == "parameter_declaration":
                text = self.extract_text_by_byte(child, source_bytes).strip()
                if text:
                    params.append(text)
        return params

    def extract_imports(self, root_node: Any, source_bytes: bytes) -> List[str]:
        imports = []

        def _traverse(node: Any):
            if node.type == "import_spec":
                text = self.extract_text_by_byte(node, source_bytes).strip()
                if text and text != '"':
                    imports.append(text)
            elif node.type == "import_declaration":
                block_text = self.extract_text_by_byte(node, source_bytes).strip()
                imports.append(block_text)
            for child in getattr(node, "children", []):
                _traverse(child)

        _traverse(root_node)
        return imports

    def _extract_call_identifier(
        self, call_node: Any, source_bytes: bytes
    ) -> Optional[str]:
        """
        Go 调用表达式解析
        
        处理形式：
          - funcName(args)
          - pkg.FuncName(args)
          - recv.Method(args)
        """
        try:
            func_part = None
            for child in call_node.children:
                ctype = child.type
                if ctype == "identifier":
                    func_part = self.extract_text_by_byte(child, source_bytes)
                elif ctype in ("selector_expression",):
                    parts = []
                    def _collect(n):
                        if n.type == "identifier":
                            parts.append(self.extract_text_by_byte(n, source_bytes))
                        for c in getattr(n, "children", []):
                            _collect(c)
                    _collect(child)
                    if parts:
                        func_part = ".".join(parts)
            return func_part
        except Exception:
            return None
