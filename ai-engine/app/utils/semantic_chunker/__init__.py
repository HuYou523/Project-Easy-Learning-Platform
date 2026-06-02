"""
语义代码分析模块

多语言源码切分与依赖图构建引擎。

核心组件：
  - models: Pydantic 数据模型（CodeChunk, DependencyEdge, ParsedProject）
  - base_parser: 抽象基类 + ParserFactory 工厂注册表
  - java_parser: Java 语言适配器
  - python_parser: Python 语言适配器
  - js_ts_parser: JavaScript/TypeScript 适配器
  - go_parser: Go 语言适配器
  - chunker: 主编排器（SemanticChunker）
"""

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
from .base_parser import BaseLanguageParser, ParserFactory
from .chunker import SemanticChunker

__all__ = [
    "CodeChunk",
    "ClassInfo",
    "FileInfo",
    "DependencyEdge",
    "ParsedProject",
    "NodeType",
    "ChunkType",
    "EdgeType",
    "BaseLanguageParser",
    "ParserFactory",
    "SemanticChunker",
]

from . import java_parser
from . import python_parser
from . import js_ts_parser
from . import go_parser

ParserFactory.register("java", java_parser.JavaParser, extensions=[".java"])
ParserFactory.register(
    "python", python_parser.PythonParser, extensions=[".py", ".pyi"]
)
ParserFactory.register(
    "javascript",
    js_ts_parser.JavaScriptParser,
    extensions=[".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx"],
)
ParserFactory.register("go", go_parser.GoParser, extensions=[".go"])
