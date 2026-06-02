"""
Python 语言解析器适配器

支持特性：
  - 类定义提取（含嵌套类）
  - 函数/方法提取（含装饰器绑定、嵌套函数）
  - from/import 语句解析（含相对导入）
  - 调用关系收集（call_expression）
"""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

from .base_parser import BaseLanguageParser
from .models import NodeType

logger = logging.getLogger(__name__)


class PythonParser(BaseLanguageParser):
    """Python 语言 Tree-sitter 解析器"""

    def get_language_name(self) -> str:
        return "python"

    def get_supported_extensions(self) -> List[str]:
        return [".py", ".pyi"]

    def get_class_node_types(self) -> List[str]:
        return ["class_definition"]

    def get_method_node_types(self) -> List[str]:
        return ["function_definition"]

    def get_call_node_types(self) -> List[str]:
        return ["call"]

    def extract_classes(
        self,
        root_node: Any,
        source_bytes: bytes,
        source_str: str,
    ) -> List[Dict[str, Any]]:
        classes = []

        def _find(node: Any):
            if node.type == "class_definition":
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
            decorators = []
            bases = []
            fields = []

            for child in class_node.children:
                ctype = child.type
                if ctype == "decorator":
                    dec_text = self.extract_text_by_byte(child, source_bytes).strip()
                    decorators.append(dec_text)
                elif ctype == "identifier":
                    name = self.extract_text_by_byte(child, source_bytes)
                elif ctype == "argument_list":
                    bases = self._extract_base_classes(child, source_bytes)
                elif ctype == "block":
                    fields = self._extract_class_fields(child, source_bytes)

            start_line = class_node.start_point[0] + 1
            end_line = class_node.end_point[0] + 1

            lines = source_str.split("\n")
            decl_line = lines[start_line - 1] if start_line <= len(lines) else ""

            skeleton_parts = [decl_line]
            for f in fields[:10]:
                skeleton_parts.append(f"    {f.get('declaration', '')}")

            return {
                "name": name,
                "node_type": NodeType.CLASS.value,
                "start_line": start_line,
                "end_line": end_line,
                "modifiers": decorators,
                "extends": bases[0] if bases else None,
                "implements": bases[1:] if len(bases) > 1 else [],
                "fields": fields,
                "method_names": [],
                "skeleton_source": "\n".join(skeleton_parts),
            }
        except Exception as e:
            logger.debug(f"[Python] 提取类信息失败: {e}")
            return None

    def _extract_base_classes(
        self, arg_list_node: Any, source_bytes: bytes
    ) -> List[str]:
        bases = []
        for child in arg_list_node.children:
            if child.type == "identifier":
                bases.append(self.extract_text_by_byte(child, source_bytes))
            elif child.type == "attribute":
                parts = []
                for sub in child.children:
                    if sub.type == "identifier":
                        parts.append(self.extract_text_by_byte(sub, source_bytes))
                if parts:
                    bases.append(".".join(parts))
        return bases

    def _extract_class_fields(
        self, block_node: Any, source_bytes: bytes
    ) -> List[Dict]:
        fields = []
        for child in block_node.children:
            if child.type == "expression_statement":
                first = getattr(child, "children", [None])[0] if hasattr(child, 'children') else None
                if first and first.type == "assignment":
                    text = self.extract_text_by_byte(first, source_bytes).strip()
                    var_name = ""
                    for sub in first.children:
                        if sub.type in ("identifier", "pattern"):
                            var_name = self.extract_text_by_byte(sub, source_bytes)
                    fields.append({
                        "type": "inferred",
                        "name": var_name,
                        "declaration": text,
                        "line": first.start_point[0] + 1,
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
                elif prev.type not in ("", "\n") and prev.type != "comment":
                    break
            return decs

        def _get_docstring(node: Any, src_lines: List[str]) -> Optional[str]:
            start = node.start_point[0] + 1
            body_idx = None
            for i, child in enumerate(node.children):
                if child.type == "block":
                    body_idx = i
                    break
            if body_idx is None:
                return None
            block_child = node.children[body_idx]
            if hasattr(block_child, "children"):
                for gc in block_child.children:
                    if gc.type == "expression_statement":
                        for ggc in getattr(gc, "children", []):
                            if ggc.type == "string":
                                ds_start = ggc.start_point[0] + 1
                                if ds_start < len(src_lines):
                                    return src_lines[ds_start - 1]
            return None

        def _find(node: Any, depth: int = 0):
            if node.type == "function_definition":
                try:
                    info = self._extract_method_detail(
                        node, source_bytes, src_lines, depth
                    )
                    if info:
                        decs = _get_decorators(node)
                        if decs:
                            info["modifiers"] = decs
                        doc = _get_docstring(node, src_lines)
                        if doc:
                            info["doc_comment"] = doc
                        info["ast_node"] = node
                        info["nesting_depth"] = depth
                        methods.append(info)
                except Exception as e:
                    logger.debug(f"[Python] 提取方法失败: {e}")
            for child in getattr(node, "children", []):
                new_depth = depth + (1 if node.type == "function_definition" else 0)
                _find(child, new_depth)

        _find(search_root)
        return methods

    def _extract_method_detail(
        self,
        func_node: Any,
        source_bytes: bytes,
        src_lines: List[str],
        nesting_depth: int = 0,
    ) -> Optional[Dict[str, Any]]:
        try:
            name = ""
            params = []
            return_annotation = ""

            for child in func_node.children:
                ctype = child.type
                if ctype == "identifier":
                    name = self.extract_text_by_byte(child, source_bytes)
                elif ctype == "parameters":
                    params = self._extract_params(child, source_bytes)
                elif ctype == "return_type":
                    ra = self.extract_text_by_byte(child, source_bytes).strip()
                    if ra.startswith("->"):
                        ra = ra[2:].strip()
                    return_annotation = ra

            start_line = func_node.start_point[0] + 1
            end_line = func_node.end_point[0] + 1

            method_src = "\n".join(src_lines[start_line - 1 : end_line])
            calls = self.extract_calls_from_node(func_node, source_bytes)

            return {
                "name": name,
                "node_type": NodeType.FUNCTION.value,
                "start_line": start_line,
                "end_line": end_line,
                "modifiers": [],
                "parameters": params,
                "return_type": return_annotation or "-> None",
                "calls": calls,
                "doc_comment": None,
                "source_code": method_src,
            }
        except Exception as e:
            logger.debug(f"[Python] 方法详情异常: {e}")
            return None

    def _extract_params(self, params_node: Any, source_bytes: bytes) -> List[str]:
        params = []
        for child in params_node.children:
            if child.type == "identifier":
                text = self.extract_text_by_byte(child, source_bytes).strip()
                if text and text not in ("self", "cls"):
                    params.append(text)
            elif child.type in (
                "default_parameter",
                "typed_parameter",
                "tuple_pattern",
                "list_pattern",
            ):
                text = self.extract_text_by_byte(child, source_bytes).strip()
                if text:
                    params.append(text)
            elif child.type == "lambda_parameters":
                pass
        return params

    def extract_imports(self, root_node: Any, source_bytes: bytes) -> List[str]:
        imports = []

        def _traverse(node: Any):
            if node.type in ("import_statement", "import_from_statement", "future_import_statement", "import_from_future_statement"):
                text = self.extract_text_by_byte(node, source_bytes).strip()
                if text:
                    imports.append(text)
            for child in getattr(node, "children", []):
                _traverse(child)

        _traverse(root_node)
        return imports

    def _extract_call_identifier(
        self, call_node: Any, source_bytes: bytes
    ) -> Optional[str]:
        """
        Python 调用表达式解析
        
        处理形式：
          - func_name(args)
          - obj.method(args)
          - module.func(args)
        """
        try:
            func_part = None
            for child in call_node.children:
                ctype = child.type
                if ctype == "identifier":
                    func_part = self.extract_text_by_byte(child, source_bytes)
                elif ctype == "attribute":
                    parts = []
                    for sub in child.children:
                        if sub.type == "identifier":
                            parts.append(self.extract_text_by_byte(sub, source_bytes))
                    if parts:
                        func_part = ".".join(parts)
            return func_part
        except Exception:
            return None
