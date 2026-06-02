"""
语义代码块数据模型

基于 Pydantic v2 的严格类型定义，用于多语言代码分析模块。
所有模型均支持 JSON 序列化，可直接导出或存入向量数据库。
"""

from __future__ import annotations

import hashlib
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class NodeType(str, Enum):
    """AST 节点类型枚举"""
    CLASS = "class"
    INTERFACE = "interface"
    ENUM = "enum"
    METHOD = "method"
    FUNCTION = "function"
    CONSTRUCTOR = "constructor"
    VARIABLE = "variable"


class ChunkType(str, Enum):
    """代码块类型枚举"""
    CLASS_SKELETON = "class_skeleton"
    METHOD_COMPLETE = "method_complete"
    METHOD_SIGNATURE = "method_signature"
    METHOD_BODY_PART = "method_body_part"
    FUNCTION_COMPLETE = "function_complete"
    IMPORT_BLOCK = "import_block"
    FILE_HEADER = "file_header"


class EdgeType(str, Enum):
    """依赖图边关系类型"""
    CALLS = "calls"
    INHERITS = "inherits"
    IMPLEMENTS = "implements"
    IMPORTS = "imports"
    CONTAINS = "contains"
    REFERENCES = "references"


class CodeChunk(BaseModel):
    """
    语义代码块 - 核心数据结构
    
    每个 Chunk 代表源码中一个逻辑完整的单元（如完整函数体），
    包含丰富的元数据用于下游的向量检索和依赖图构建。
    
    Attributes:
        chunk_id: 全局唯一标识符，格式: {file_path}#{symbol_name}#{line_range}
        file_path: 源码文件的绝对路径
        code_content: 代码块的完整文本内容（含注释和装饰器）
        symbol_name: 符号名称（类名/方法名/函数名）
        node_type: AST 节点类型
        metadata: 扩展元数据字典
    """
    
    model_config = {"extra": "allow"}
    
    chunk_id: str = Field(
        description="唯一标识符，格式: file_path#symbol_name#line_range"
    )
    file_path: str = Field(description="源码文件绝对路径")
    code_content: str = Field(description="代码块完整文本")
    symbol_name: str = Field(description="符号名（类名/方法名/函数名）")
    node_type: NodeType = Field(default=NodeType.METHOD, description="AST 节点类型")
    
    start_line: int = Field(default=0, ge=1, description="起始行号（1-based）")
    end_line: int = Field(default=0, ge=1, description="结束行号（1-based）")
    
    language: str = Field(default="", description="编程语言标识")
    chunk_type: ChunkType = Field(default=ChunkType.METHOD_COMPLETE)
    
    class_name: Optional[str] = Field(default=None, description="所属类名（仅方法有意义）")
    modifiers: List[str] = Field(default_factory=list, description="访问修饰符列表")
    parameters: List[str] = Field(default_factory=list, description="参数列表")
    return_type: str = Field(default="", description="返回值类型")
    
    complexity: int = Field(default=0, ge=0, description="圈复杂度估算")
    imports: List[str] = Field(default_factory=list, description="相关导入语句")
    calls: List[str] = Field(default_factory=list, description="内部调用列表")
    doc_comment: Optional[str] = Field(default=None, description="关联文档注释")
    
    metadata: Dict[str, Any] = Field(
        default_factory=dict,
        description="扩展元数据（如 extends, implements 等）"
    )

    @property
    def line_range(self) -> str:
        """返回行范围字符串，如 '45-120'"""
        return f"{self.start_line}-{self.end_line}"

    @property
    def content_hash(self) -> str:
        """返回内容 SHA256 哈希（用于去重）"""
        return hashlib.sha256(self.code_content.encode("utf-8")).hexdigest()[:16]

    @classmethod
    def build_id(
        cls,
        file_path: str,
        symbol_name: str,
        line_start: int,
        line_end: int,
    ) -> str:
        """
        构建标准格式的 chunk_id
        
        Args:
            file_path: 文件路径
            symbol_name: 符号名称
            line_start: 起始行
            line_end: 结束行
            
        Returns:
            格式化的 chunk_id 字符串
        """
        safe_path = str(file_path).replace("\\", "/").replace("/", "_").lstrip("_")
        return f"{safe_path}#{symbol_name}#{line_start}-{line_end}"


class ClassInfo(BaseModel):
    """类/接口/枚举信息"""
    
    model_config = {"extra": "allow"}
    
    name: str = Field(description="类名/接口名/枚举名")
    node_type: NodeType = Field(default=NodeType.CLASS)
    file_path: str = Field(default="")
    
    start_line: int = Field(default=0, ge=1)
    end_line: int = Field(default=0, ge=1)
    
    modifiers: List[str] = Field(default_factory=list)
    extends: Optional[str] = Field(default=None)
    implements: List[str] = Field(default_factory=list)
    
    fields: List[Dict[str, Any]] = Field(default_factory=list)
    method_names: List[str] = Field(default_factory=list)
    skeleton_source: str = Field(default="")


class FileInfo(BaseModel):
    """文件级元数据"""
    
    model_config = {"extra": "allow"}
    
    file_path: str
    language: str = ""
    total_lines: int = 0
    
    imports: List[str] = Field(default_factory=list)
    classes: List[ClassInfo] = Field(default_factory=list)
    functions: List[str] = Field(default_factory=list)  # 顶层函数（Python）
    
    @property
    def file_name(self) -> str:
        return Path(self.file_path).name


class DependencyEdge(BaseModel):
    """
    依赖图边关系
    
    描述两个代码符号之间的依赖关系。
    """
    
    model_config = {"extra": "allow"}
    
    source_id: str = Field(description="起始节点 ID（调用方/子类）")
    target_id: str = Field(description="目标节点 ID（被调用方/父类）")
    edge_type: EdgeType = Field(description="边关系类型")
    
    weight: float = Field(default=1.0, ge=0.0, description="关系权重")
    metadata: Dict[str, Any] = Field(
        default_factory=dict,
        description="附加信息（如调用行号、导入路径等）"
    )


class ParsedProject(BaseModel):
    """
    解析后的项目完整结果
    
    包含所有代码块、依赖图、统计信息，
    可直接序列化为 JSON 或传递给下游处理管线。
    """
    
    model_config = {"extra": "allow"}
    
    project_path: str
    language: str = ""
    
    chunks: List[CodeChunk] = Field(default_factory=list)
    files: List[FileInfo] = Field(default_factory=list)
    
    edges: List[DependencyEdge] = Field(default_factory=list)
    
    stats: Dict[str, Any] = Field(default_factory=dict)
    
    @property
    def total_chunks(self) -> int:
        return len(self.chunks)

    @property
    def total_edges(self) -> int:
        return len(self.edges)

    def get_chunks_by_file(self, file_path: str) -> List[CodeChunk]:
        """按文件路径过滤代码块"""
        return [c for c in self.chunks if c.file_path == file_path]

    def get_edges_for_symbol(self, symbol_id: str) -> List[DependencyEdge]:
        """获取某符号的所有出边"""
        return [e for e in self.edges if e.source_id == symbol_id]


class CoreChunkResult(BaseModel):
    """单个逻辑块的结构化解析结果"""

    chunk_title: str = Field(description="逻辑块标题，简洁概括功能")
    explanation: str = Field(description="通俗易懂的大白话解释，屏蔽噪音语法")
    start_line: int = Field(ge=1, description="起始行号（1-based）")
    end_line: int = Field(ge=1, description="结束行号（1-based）")
    beginner_trap: Optional[str] = Field(default=None, description="初学者易踩坑点")
    is_core_logic: bool = Field(default=True, description="是否为核心业务逻辑")


class FAQItem(BaseModel):
    """常见小白问答"""

    question: str = Field(description="常见小白疑问")
    answer: str = Field(description="对应解答")


class FileAnalysisResult(BaseModel):
    """单个源码文件的结构化解析结果"""

    module_name: str = Field(description="模块名称")
    one_line_summary: str = Field(max_length=30, description="不超过20字的一句话概括")
    life_analogy: str = Field(description="用生活事物进行通俗类比")
    core_chunks: List[CoreChunkResult] = Field(default_factory=list, description="逻辑块列表")
    faq_for_beginners: List[FAQItem] = Field(default_factory=list, description="常见小白问答")
