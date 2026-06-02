"""
JavaScript / TypeScript 语言解析器适配器

支持特性：
  - class / interface / type alias 提取
  - function / method / arrow function / generator 提取
  - import / export / require 解析
  - 调用关系收集
"""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

from .base_parser import BaseLanguageParser
from .models import NodeType

logger = logging.getLogger(__name__)


class JavaScriptParser(BaseLanguageParser):
    """JavaScript/TypeScript 语言 Tree-sitter 解析器"""

    def get_language_name(self) -> str:
        return "javascript"

    def get_supported_extensions(self) -> List[str]:
        return [".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx"]

    def get_class_node_types(self) -> List[str]:
        return [
            "class_declaration",
            "class_expression",
            "interface_declaration",
            "type_alias_declaration",
            "enum_declaration",
        ]

    def get_method_node_types(self) -> List[str]:
        return [
            "function_declaration",
            "generator_function_declaration",
            "method_definition",
            "arrow_function",
            "function_expression",
            "generator_function_expression",
            "public_field_definition",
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
            if node.type in ("class_declaration", "class_expression"):
                info = self._extract_class_info(node, source_bytes, source_str)
                if info:
                    info["ast_node"] = node
                    classes.append(info)
            elif node.type == "interface_declaration":
                info = self._extract_interface_info(node, source_bytes, source_str)
                if info:
                    info["ast_node"] = node
                    classes.append(info)
            for child in getattr(node, "children", []):
                _find(child)

        _find(root_node)
        return classes

    def _extract_class_info(
        self,
        class_node: Any,
        source_bytes: bytes,
        source_str: str,
    ) -> Optional[Dict[str, Any]]:
        try:
            name = ""
            decorators = []
            extends = None
            implements = []
            fields = []

            for child in class_node.children:
                ctype = child.type
                if ctype == "decorator":
                    dec_text = self.extract_text_by_byte(child, source_bytes).strip()
                    decorators.append(dec_text)
                elif ctype == "identifier":
                    name = self.extract_text_by_byte(child, source_bytes)
                elif ctype == "class_heritage":
                    extends, implements = self._extract_heritage(
                        child, source_bytes
                    )
                elif (
                    ctype == "public_field_definition"
                    or ctype == "field_definition"
                ):
                    fi = self._extract_ts_field(child, source_bytes)
                    if fi:
                        fields.append(fi)

            start_line = class_node.start_point[0] + 1
            end_line = class_node.end_point[0] + 1
            lines = source_str.split("\n")
            decl_line = lines[start_line - 1] if start_line <= len(lines) else ""

            skeleton_parts = [decl_line]
            for f in fields[:10]:
                skeleton_parts.append(f"    {f.get('declaration', '')}")

            return {
                "name": name or "(anonymous)",
                "node_type": NodeType.CLASS.value,
                "start_line": start_line,
                "end_line": end_line,
                "modifiers": decorators,
                "extends": extends,
                "implements": implements,
                "fields": fields,
                "method_names": [],
                "skeleton_source": "\n".join(skeleton_parts),
            }
        except Exception as e:
            logger.debug(f"[JS] 提取类信息失败: {e}")
            return None

    def _extract_interface_info(
        self,
        iface_node: Any,
        source_bytes: bytes,
        source_str: str,
    ) -> Optional[Dict[str, Any]]:
        try:
            name = ""
            extends = []

            for child in iface_node.children:
                if child.type == "identifier":
                    name = self.extract_text_by_byte(child, source_bytes)
                elif child.type == "interface_heritage":
                    for sub in child.children:
                        if sub.type == "type_identifier":
                            extends.append(
                                self.extract_text_by_byte(sub, source_bytes)
                            )

            start_line = iface_node.start_point[0] + 1
            end_line = iface_node.end_point[0] + 1

            return {
                "name": name,
                "node_type": NodeType.INTERFACE.value,
                "start_line": start_line,
                "end_line": end_line,
                "modifiers": [],
                "extends": None,
                "implements": [],
                "fields": [],
                "method_names": [],
                "skeleton_source": "",
            }
        except Exception as e:
            logger.debug(f"[JS] 提取接口信息失败: {e}")
            return None

    def _extract_heritage(
        self, heritage_node: Any, source_bytes: bytes
    ) -> tuple:
        extends = None
        implements = []
        for child in heritage_node.children:
            if child.type == "extends_clause":
                for sub in child.children:
                    if sub.type in (
                        "type_identifier",
                        "identifier",
                        "member_expression",
                    ):
                        t = self._extract_type_ref(sub, source_bytes)
                        if t:
                            extends = t
            elif child.type == "implements_clause":
                for sub in child.children:
                    if sub.type in ("type_identifier", "identifier"):
                        implements.append(
                            self.extract_text_by_byte(sub, source_bytes)
                        )
        return extends, implements

    def _extract_type_ref(self, node: Any, source_bytes: bytes) -> Optional[str]:
        parts = []
        def _collect(n):
            if n.type in ("identifier", "type_identifier"):
                parts.append(self.extract_text_by_byte(n, source_bytes))
            for c in getattr(n, "children", []):
                _collect(c)
        _collect(node)
        return ".".join(parts) if parts else None

    def _extract_ts_field(
        self, field_node: Any, source_bytes: bytes
    ) -> Optional[Dict]:
        try:
            text = self.extract_text_by_byte(field_node, source_bytes).strip().rstrip(";")
            name = ""
            for child in field_node.children:
                if child.type == "property_identifier":
                    name = self.extract_text_by_byte(child, source_bytes)
            return {
                "type": "ts_field",
                "name": name,
                "declaration": text,
                "line": field_node.start_point[0] + 1,
            }
        except Exception:
            return None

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

        def _get_decorators(node: Any) -> List[str]:
            decs = []
            parent = getattr(node, "parent", None)
            if not parent:
                return decs
            children = getattr(parent, "children", [])
            idx = -1
            for i, c in enumerate(children):
                if c is node:
                    idx = i
                    break
            if idx < 0:
                return decs
            for j in range(idx - 1, -1, -1):
                prev = children[j]
                if prev.type == "decorator":
                    decs.insert(0, self.extract_text_by_byte(prev, source_bytes).strip())
                elif prev.type not in ("",):
                    break
            return decs

        def _find(node: Any):
            if node.type in self.get_method_node_types():
                try:
                    info = self._extract_method_detail(
                        node, source_bytes, src_lines
                    )
                    if info:
                        decs = _get_decorators(node)
                        if decs:
                            info["modifiers"] = decs
                        info["ast_node"] = node
                        methods.append(info)
                except Exception as e:
                    logger.debug(f"[JS] 提取方法失败: {e}")
            for child in getattr(node, "children", []):
                _find(child)

        _find(search_root)
        return methods

    def _extract_method_detail(
        self,
        func_node: Any,
        source_bytes: bytes,
        src_lines: List[str],
    ) -> Optional[Dict[str, Any]]:
        try:
            name = ""
            params = []
            return_type = ""

            ntype = func_node.type

            if ntype == "method_definition":
                for child in func_node.children:
                    if child.type == "property_identifier":
                        name = self.extract_text_by_byte(child, source_bytes)
                    elif child.type == "formal_parameters":
                        params = self._extract_params(child, source_bytes)
                    elif child.type == "type_annotation":
                        return_type = self.extract_text_by_byte(
                            child, source_bytes
                        ).strip()

            elif ntype in (
                "function_declaration",
                "generator_function_declaration",
            ):
                for child in func_node.children:
                    if child.type == "identifier":
                        name = self.extract_text_by_byte(child, source_bytes)
                    elif child.type == "formal_parameters":
                        params = self._extract_params(child, source_bytes)
                    elif child.type == "type_annotation":
                        return_type = self.extract_text_by_byte(
                            child, source_bytes
                        ).strip()

            elif ntype in ("arrow_function", "function_expression"):
                name = "(anonymous)"
                for child in func_node.children:
                    if child.type == "formal_parameters":
                        params = self._extract_params(child, source_bytes)
                    elif child.type == "type_annotation":
                        return_type = self.extract_text_by_byte(
                            child, source_bytes
                        ).strip()

            start_line = func_node.start_point[0] + 1
            end_line = func_node.end_point[0] + 1

            method_src = "\n".join(src_lines[start_line - 1 : end_line])
            calls = self.extract_calls_from_node(func_node, source_bytes)

            node_type_map = {
                "method_definition": NodeType.METHOD,
                "arrow_function": NodeType.FUNCTION,
                "function_declaration": NodeType.FUNCTION,
                "function_expression": NodeType.FUNCTION,
                "generator_function_declaration": NodeType.FUNCTION,
                "generator_function_expression": NodeType.FUNCTION,
            }

            return {
                "name": name,
                "node_type": node_type_map.get(ntype, NodeType.FUNCTION).value,
                "start_line": start_line,
                "end_line": end_line,
                "modifiers": [],
                "parameters": params,
                "return_type": return_type or ": any",
                "calls": calls,
                "doc_comment": None,
                "source_code": method_src,
            }
        except Exception as e:
            logger.debug(f"[JS] 方法详情异常: {e}")
            return None

    def _extract_params(self, params_node: Any, source_bytes: bytes) -> List[str]:
        params = []
        for child in params_node.children:
            if child.type in (
                "formal_parameter",
                "rest_parameter",
                "assignment_pattern",
            ):
                text = self.extract_text_by_byte(child, source_bytes).strip()
                if text:
                    params.append(text)
        return params

    def extract_imports(self, root_node: Any, source_bytes: bytes) -> List[str]:
        imports = []

        def _traverse(node: Any):
            if node.type in (
                "import_statement",
                "export_statement",
            ):
                text = self.extract_text_by_byte(node, source_bytes).strip()
                if text:
                    imports.append(text)
            elif node.type == "expression_statement":
                for child in getattr(node, "children", []):
                    if child.type == "call_expression":
                        call_text = self.extract_text_by_byte(child, source_bytes).strip()
                        if call_text.startswith("require("):
                            imports.append(call_text + ";")
            for child in getattr(node, "children", []):
                _traverse(child)

        _traverse(root_node)
        return imports

    def _extract_call_identifier(
        self, call_node: Any, source_bytes: bytes
    ) -> Optional[str]:
        """
        JS/TS 调用表达式解析
        
        处理形式：
          - func(args)
          - obj.method(args)
          - obj.method?.(args) (optional chaining)
          - new Constructor(args)
        """
        try:
            func_part = None
            for child in call_node.children:
                ctype = child.type
                if ctype == "identifier":
                    func_part = self.extract_text_by_byte(child, source_bytes)
                elif ctype in ("member_expression", "property_lookup_expression"):
                    parts = []
                    def _collect(n):
                        if n.type in ("identifier", "property_identifier"):
                            parts.append(self.extract_text_by_byte(n, source_bytes))
                        for c in getattr(n, "children", []):
                            _collect(c)
                    _collect(child)
                    if parts:
                        func_part = ".".join(parts)
            return func_part
        except Exception:
            return None
