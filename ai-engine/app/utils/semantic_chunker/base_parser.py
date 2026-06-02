"""
Tree-sitter 抽象解析器基类与工厂注册表

采用工厂模式设计，支持动态注册和加载不同语言的语法解析器。
新增语言支持时，只需：
  1. 继承 BaseLanguageParser
  2. 实现 abstract methods
  3. 调用 ParserFactory.register() 注册
"""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional, Type

logger = logging.getLogger(__name__)


class BaseLanguageParser(ABC):
    """
    多语言 AST 解析器抽象基类
    
    所有语言适配器必须继承此类并实现以下抽象方法：
    - get_language_name(): 返回语言标识
    - get_node_type_mappings(): 返回节点类型映射
    - extract_classes(): 提取类/接口/枚举声明
    - extract_methods(): 提取方法/函数定义
    - extract_imports(): 提取导入语句
    - extract_calls(): 提取函数调用关系
    
    设计原则：
    - 鲁棒性：每个方法内部必须 try-except，单个失败不影响整体
    - 可扩展：通过 Query Files 或子类扩展，无需修改核心逻辑
    """

    def __init__(self, parser: Any):
        """
        初始化解析器
        
        Args:
            parser: tree-sitter.Parser 实例（已绑定对应语言的语法库）
        """
        self._parser = parser
        self._language = self.get_language_name()

    @property
    def parser(self) -> Any:
        return self._parser

    @property
    def language(self) -> str:
        return self._language

    @abstractmethod
    def get_language_name(self) -> str:
        """返回语言标识符（如 'java', 'python', 'javascript'）"""
        ...

    @abstractmethod
    def get_supported_extensions(self) -> List[str]:
        """返回支持的文件扩展名列表（如 ['.java']）"""
        ...

    @abstractmethod
    def get_class_node_types(self) -> List[str]:
        """
        返回该语言中代表"类/接口/枚举"的 AST 节点类型名
        
        示例：
          Java: ['class_declaration', 'interface_declaration', 'enum_declaration']
          Python: ['class_definition']
          JS:   ['class_declaration', 'class_expression']
        """
        ...

    @abstractmethod
    def get_method_node_types(self) -> List[str]:
        """
        返回该语言中代表"方法/函数/构造器"的 AST 节点类型名
        
        示例：
          Java: ['method_declaration', 'constructor_declaration']
          Python: ['function_definition']
          JS:   ['function_declaration', 'method_definition', 'arrow_function']
        """
        ...

    @abstractmethod
    def extract_classes(
        self,
        root_node: Any,
        source_bytes: bytes,
        source_str: str,
    ) -> List[Dict[str, Any]]:
        """
        从 AST 中提取所有类/接口/枚举声明及其元数据
        
        Args:
            root_node: AST 根节点
            source_bytes: 源码字节数组（用于安全文本提取）
            source_str: 源码字符串
            
        Returns:
            包含类信息的字典列表，每项至少包含：
            - 'name': 类名
            - 'node_type': NodeType 枚举值
            - 'start_line', 'end_line': 行范围
            - 'modifiers': 修饰符列表
            - 'extends': 父类（可选）
            - 'implements': 实现的接口列表（可选）
            - 'ast_node': 原始 AST 节点引用（用于后续深度分析）
        """
        ...

    @abstractmethod
    def extract_methods(
        self,
        root_node: Any,
        source_bytes: bytes,
        source_str: str,
        class_node: Optional[Any] = None,
    ) -> List[Dict[str, Any]]:
        """
        从 AST 中提取所有方法/函数定义
        
        Args:
            root_node: AST 根节点或类节点（若在类范围内搜索）
            source_bytes: 源码字节数组
            source_str: 源码字符串
            class_node: 可选的父类 AST 节点（用于限定搜索范围）
            
        Returns:
            包含方法信息的字典列表，每项至少包含：
            - 'name': 方法名
            - 'node_type': NodeType 枚举值
            - 'start_line', 'end_line': 行范围
            - 'modifiers': 修饰符列表
            - 'parameters': 参数列表
            - 'return_type': 返回值类型
            - 'calls': 内部调用的函数名列表
            - 'doc_comment': 关联注释（可选）
            - 'source_code': 完整源码文本
            - 'ast_node': 原始 AST 节点引用
        """
        ...

    @abstractmethod
    def extract_imports(
        self,
        root_node: Any,
        source_bytes: bytes,
    ) -> List[str]:
        """
        提取文件中的所有导入语句
        
        Args:
            root_node: AST 根节点
            source_bytes: 源码字节数组
            
        Returns:
            导入语句原始文本列表
        """
        ...

    def extract_calls_from_node(
        self,
        method_node: Any,
        source_bytes: bytes,
    ) -> List[str]:
        """
        从方法/函数节点中提取所有内部调用（通用实现）
        
        子类可覆盖此方法以处理语言特定的调用模式。
        
        Args:
            method_node: 方法/函数的 AST 节点
            source_bytes: 源码字节数组
            
        Returns:
            被调用的函数/方法名称列表（去重）
        """
        calls = set()
        call_node_types = self.get_call_node_types()

        def _traverse(node: Any) -> None:
            node_type = getattr(node, "type", "")
            if node_type in call_node_types:
                name = self._extract_call_identifier(node, source_bytes)
                if name:
                    calls.add(name)
            for child in getattr(node, "children", []):
                _traverse(child)

        body_found = False
        for child in getattr(method_node, "children", []):
            ctype = getattr(child, "type", "")
            if ctype in ("body", "block", "suite"):
                body_found = True
                _traverse(child)
            elif body_found:
                _traverse(child)

        return list(calls)[:30]

    def get_call_node_types(self) -> List[str]:
        """
        返回该语言中代表"函数调用"的 AST 节点类型名
        
        子类应覆盖此方法以返回语言特定的调用节点类型。
        
        示例：
          Java: ['method_invocation']
          Python: ['call']
          JS:   ['call_expression']
        """
        return ["call_expression", "method_invocation"]

    def _extract_call_identifier(
        self,
        call_node: Any,
        source_bytes: bytes,
    ) -> Optional[str]:
        """
        从调用表达式中提取被调用标识符（通用默认实现）
        
        子类应覆盖此方法以正确处理各语言的调用表达式结构。
        """
        try:
            raw = source_bytes[call_node.start_byte : call_node.end_byte].decode("utf-8", errors="ignore")
            if "(" in raw:
                return raw.split("(")[0].strip().split(".")[-1]
        except Exception:
            pass
        return None

    def extract_text_by_byte(self, node: Any, source_bytes: bytes) -> str:
        """使用字节索引安全提取节点文本"""
        try:
            return source_bytes[node.start_byte : node.end_byte].decode("utf-8", errors="ignore")
        except Exception:
            return ""

    def safe_parse(self, source_bytes: bytes) -> Optional[Any]:
        """
        安全执行 AST 解析（自动捕获异常）
        
        Args:
            source_bytes: 源码字节数组
            
        Returns:
            AST 根节点或 None（解析失败时不抛异常）
        """
        try:
            tree = self._parser.parse(source_bytes)
            return tree.root_node
        except Exception as e:
            logger.warning(f"[{self._language}] AST 解析失败: {e}")
            return None


class ParserFactory:
    """
    解析器工厂 - 单例注册表
    
    使用方式：
        # 注册解析器
        ParserFactory.register('java', JavaParser)
        ParserFactory.register('python', PythonParser)
        
        # 获取解析器实例
        parser = ParserFactory.create('java', ts_parser)
        
        # 按扩展名查找
        parser_cls = ParserFactory.find_by_extension('.java')
    """

    _registry: Dict[str, Type[BaseLanguageParser]] = {}
    _ext_map: Dict[str, str] = {}

    @classmethod
    def register(
        cls,
        language: str,
        parser_class: Type[BaseLanguageParser],
        extensions: Optional[List[str]] = None,
    ) -> None:
        """
        注册一种语言的解析器类
        
        Args:
            language: 语言标识（如 'java'）
            parser_class: 解析器类（必须继承 BaseLanguageParser）
            extensions: 支持的文件扩展名列表（可选）
        """
        if not issubclass(parser_class, BaseLanguageParser):
            raise TypeError(
                f"{parser_class.__name__} 必须继承 BaseLanguageParser"
            )
        cls._registry[language.lower()] = parser_class
        if extensions:
            for ext in extensions:
                cls._ext_map[ext.lower()] = language.lower()
        logger.debug(f"[ParserFactory] 已注册: {language} -> {parser_class.__name__}")

    @classmethod
    def create(cls, language: str, ts_parser: Any) -> BaseLanguageParser:
        """
        创建指定语言的解析器实例
        
        Args:
            language: 语言标识
            ts_parser: tree-sitter.Parser 实例
            
        Returns:
            解析器实例
            
        Raises:
            ValueError: 该语言未注册
        """
        lang_lower = language.lower()
        if lang_lower not in cls._registry:
            registered = ", ".join(cls._registry.keys()) or "(无)"
            raise ValueError(
                f"不支持的语言: '{language}'。已注册: {registered}"
            )
        parser_class = cls._registry[lang_lower]
        return parser_class(ts_parser)

    @classmethod
    def find_by_extension(cls, ext: str) -> Optional[str]:
        """
        根据文件扩展名查找对应的语言标识
        
        Args:
            ext: 文件扩展名（如 '.java', '.py'）
            
        Returns:
            语言标识字符串或 None
        """
        return cls._ext_map.get(ext.lower())

    @classmethod
    def supported_languages(cls) -> List[str]:
        """返回所有已注册的语言标识列表"""
        return list(cls._registry.keys())

    @classmethod
    def supported_extensions(cls) -> List[str]:
        """返回所有已注册的文件扩展名列表"""
        return list(cls._ext_map.keys())

    @classmethod
    def is_registered(cls, language: str) -> bool:
        """检查某语言是否已注册"""
        return language.lower() in cls._registry
