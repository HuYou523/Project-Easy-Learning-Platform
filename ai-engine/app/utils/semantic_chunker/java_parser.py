"""
Java 语言解析器适配器

支持特性：
  - 类/接口/枚举声明提取
  - 方法/构造器提取（含注解绑定）
  - import 语句解析
  - 方法调用关系收集
  - 继承与实现关系提取
"""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

from .base_parser import BaseLanguageParser
from .models import NodeType

logger = logging.getLogger(__name__)


class JavaParser(BaseLanguageParser):
    """Java 语言 Tree-sitter 解析器"""

    def get_language_name(self) -> str:
        return "java"

    def get_supported_extensions(self) -> List[str]:
        return [".java"]

    def get_class_node_types(self) -> List[str]:
        return [
            "class_declaration",
            "interface_declaration",
            "enum_declaration",
            "record_declaration",
        ]

    def get_method_node_types(self) -> List[str]:
        return [
            "method_declaration",
            "constructor_declaration",
        ]

    def get_call_node_types(self) -> List[str]:
        return ["method_invocation"]

    def extract_classes(
        self,
        root_node: Any,
        source_bytes: bytes,
        source_str: str,
    ) -> List[Dict[str, Any]]:
        classes = []

        def _find(node: Any):
            if node.type in self.get_class_node_types():
                info = self._extract_class_info(node, source_bytes, source_str)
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
            modifiers = []
            extends = None
            implements = []
            fields = []
            type_decl = class_node.type

            if type_decl == "interface_declaration":
                node_type = NodeType.INTERFACE
            elif type_decl == "enum_declaration":
                node_type = NodeType.ENUM
            else:
                node_type = NodeType.CLASS

            for child in class_node.children:
                ctype = child.type

                if ctype == "modifiers":
                    for mod in child.children:
                        if mod.type != "annotation":
                            t = self.extract_text_by_byte(mod, source_bytes).strip()
                            if t:
                                modifiers.append(t)

                elif ctype == "identifier":
                    name = self.extract_text_by_byte(child, source_bytes)

                elif ctype == "extends_clause":
                    extends = self._extract_type_identifier(child, source_bytes)

                elif ctype == "implements_clause":
                    implements = self._extract_interface_list(child, source_bytes)

                elif ctype == "field_declaration":
                    fi = self._extract_field_info(child, source_bytes)
                    if fi:
                        fields.append(fi)

            start_line = class_node.start_point[0] + 1
            end_line = class_node.end_point[0] + 1

            skeleton = self._build_skeleton(
                class_node, source_bytes, source_str, name, modifiers, fields
            )

            return {
                "name": name,
                "node_type": node_type.value,
                "start_line": start_line,
                "end_line": end_line,
                "modifiers": modifiers,
                "extends": extends,
                "implements": implements,
                "fields": fields,
                "method_names": [],
                "skeleton_source": skeleton,
            }
        except Exception as e:
            logger.debug(f"[Java] 提取类信息失败: {e}")
            return None

    def _extract_type_identifier(self, node: Any, source_bytes: bytes) -> Optional[str]:
        parts = []
        for child in node.children:
            if child.type in ("type_identifier", "identifier", "scoped_type_identifier"):
                parts.append(self.extract_text_by_byte(child, source_bytes))
        return ".".join(parts) if parts else None

    def _extract_interface_list(self, node: Any, source_bytes: bytes) -> List[str]:
        interfaces = []
        for child in node.children:
            if child.type in ("type_identifier", "identifier", "scoped_type_identifier"):
                interfaces.append(self.extract_text_by_byte(child, source_bytes))
            elif child.type == "type_list":
                for sub in child.children:
                    if sub.type in (
                        "type_identifier",
                        "identifier",
                        "scoped_type_identifier",
                    ):
                        interfaces.append(self.extract_text_by_byte(sub, source_bytes))
        return interfaces

    def _extract_field_info(self, field_node: Any, source_bytes: bytes) -> Optional[Dict]:
        try:
            text = self.extract_text_by_byte(field_node, source_bytes).strip().rstrip(";")
            field_type = ""
            field_name = ""
            for child in field_node.children:
                if child.type == "type":
                    field_type = self.extract_text_by_byte(child, source_bytes)
                elif child.type == "variable_declarator":
                    for sub in child.children:
                        if sub.type == "identifier":
                            field_name = self.extract_text_by_byte(sub, source_bytes)
                elif child.type == "identifier":
                    field_name = self.extract_text_by_byte(child, source_bytes)
            return {
                "type": field_type,
                "name": field_name,
                "declaration": text,
                "line": field_node.start_point[0] + 1,
            }
        except Exception:
            return None

    def _build_skeleton(
        self,
        class_node: Any,
        source_bytes: bytes,
        source_str: str,
        name: str,
        modifiers: List[str],
        fields: List[Dict],
    ) -> str:
        lines = []
        decl_start = class_node.start_point[0]
        src_lines = source_str.split("\n")
        if decl_start < len(src_lines):
            lines.append(src_lines[decl_start])
        for f in fields:
            lines.append(f"    {f.get('declaration', '')}")
        return "\n".join(lines)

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

        def _extract_comment_before(node: Any) -> Optional[str]:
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
            if prev.type in ("line_comment", "block_comment", "doc_comment"):
                return self.extract_text_by_byte(prev, source_bytes)
            return None

        def _find(node: Any):
            if node.type in self.get_method_node_types():
                try:
                    info = self._extract_method_detail(
                        node, source_bytes, source_str, src_lines
                    )
                    if info:
                        doc = _extract_comment_before(node)
                        if doc:
                            info["doc_comment"] = doc
                        info["ast_node"] = node
                        methods.append(info)
                except Exception as e:
                    logger.debug(f"[Java] 提取方法失败: {e}")
            for child in getattr(node, "children", []):
                _find(child)

        _find(search_root)
        return methods

    def _extract_method_detail(
        self,
        method_node: Any,
        source_bytes: bytes,
        source_str: str,
        src_lines: List[str],
    ) -> Optional[Dict[str, Any]]:
        try:
            name = ""
            modifiers = []
            params = []
            return_type = ""

            for child in method_node.children:
                ctype = child.type
                if ctype == "modifiers":
                    for mod in child.children:
                        if mod.type != "annotation":
                            t = self.extract_text_by_byte(mod, source_bytes).strip()
                            if t:
                                modifiers.append(t)
                elif ctype == "identifier":
                    name = self.extract_text_by_byte(child, source_bytes)
                elif ctype in ("type", "type_identifier", "void_type", "primitive_type", "floating_point_type", "integral_type"):
                    rt = self.extract_text_by_byte(child, source_bytes).strip()
                    if rt and ctype != "identifier":
                        return_type = rt
                elif ctype == "formal_parameters":
                    params = self._extract_params(child, source_bytes)

            start_line = method_node.start_point[0] + 1
            end_line = method_node.end_point[0] + 1

            method_src = "\n".join(src_lines[start_line - 1 : end_line])

            calls = self.extract_calls_from_node(method_node, source_bytes)

            node_type = (
                NodeType.CONSTRUCTOR
                if method_node.type == "constructor_declaration"
                else NodeType.METHOD
            )

            return {
                "name": name,
                "node_type": node_type.value,
                "start_line": start_line,
                "end_line": end_line,
                "modifiers": modifiers,
                "parameters": params,
                "return_type": return_type or "void",
                "calls": calls,
                "doc_comment": None,
                "source_code": method_src,
            }
        except Exception as e:
            logger.debug(f"[Java] 方法详情提取异常: {e}")
            return None

    def _extract_params(self, params_node: Any, source_bytes: bytes) -> List[str]:
        params = []
        for child in params_node.children:
            if child.type in ("formal_parameter", "variable_declarator"):
                text = self.extract_text_by_byte(child, source_bytes).strip()
                if text:
                    params.append(text)
            elif child.type == "variadic_parameter":
                text = self.extract_text_by_byte(child, source_bytes).strip()
                if text:
                    params.append(text)
        return params

    def extract_imports(self, root_node: Any, source_bytes: bytes) -> List[str]:
        imports = []

        def _traverse(node: Any):
            if node.type in ("import_declaration",):
                text = self.extract_text_by_byte(node, source_bytes).strip()
                if text and not text.startswith("//"):
                    imports.append(text)
            for child in getattr(node, "children", []):
                _traverse(child)

        _traverse(root_node)
        return imports

    def _extract_call_identifier(
        self, call_node: Any, source_bytes: bytes
    ) -> Optional[str]:
        """
        Java 特有的方法调用表达式解析
        
        处理以下形式（基于 tree-sitter-java 实际 AST 结构）：
          - methodName(args)           → identifier
          - obj.methodName(args)       → identifier . identifier
          - a.b.methodName(args)       → identifier . identifier . identifier
          - ClassName.staticMethod(args)
        
        AST 结构示例：
          method_invocation
            identifier    ← 对象名 (如 "orderService")
            .
            identifier    ← 方法名 (如 "createOrder")
            argument_list
              (
              ...
              )
        """
        try:
            parts = []
            for child in call_node.children:
                ctype = child.type
                if ctype == "identifier":
                    parts.append(self.extract_text_by_byte(child, source_bytes))
                elif ctype in ("field_access",):
                    for sub in child.children:
                        if sub.type == "identifier":
                            parts.append(self.extract_text_by_byte(sub, source_bytes))

            if len(parts) >= 2:
                return ".".join(parts)
            elif len(parts) == 1:
                return parts[0]
        except Exception:
            pass
        return None
