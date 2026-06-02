"""
文档生成引擎测试

测试 DocumentGenerationEngine 和 KnowledgeAugmenter 的核心功能：
1. 知识增强器 - 概念缓存和生成
2. 文档生成引擎 - 全局导读、架构文档、模块文档、核心链路
3. 输出目录结构验证

运行方式：
  cd g:\Ai_Project\projectStudyHelper\ai-engine
  python tests/scripts/test_doc_generation.py
"""

import asyncio
import json
import logging
import os
import sys
from pathlib import Path
from typing import Any, Dict, List

# 添加项目根目录到 Python 路径
project_root = Path(__file__).parent.parent.parent
sys.path.insert(0, str(project_root))

from app.utils.semantic_chunker.models import (
    CodeChunk,
    ChunkType,
    DependencyEdge,
    EdgeType,
    FileInfo,
    NodeType,
    ParsedProject,
)

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
)
logger = logging.getLogger(__name__)


def create_mock_project() -> ParsedProject:
    """创建一个模拟的 ParsedProject 用于测试"""
    
    chunks = [
        CodeChunk(
            chunk_id="src/main.py#App#1-50",
            file_path="src/main.py",
            code_content="class App:\n    def __init__(self):\n        pass\n    def run(self):\n        pass",
            symbol_name="App",
            node_type=NodeType.CLASS,
            start_line=1,
            end_line=50,
            language="python",
            chunk_type=ChunkType.CLASS_SKELETON,
            metadata={
                "summary": "应用主入口类，负责初始化和启动整个系统",
                "concepts": ["依赖注入", "单例模式", "应用生命周期"],
                "pagerank": 0.85,
                "importance_level": "critical",
                "final_score": 0.92,
            },
        ),
        CodeChunk(
            chunk_id="src/services/user_service.py#UserService#10-120",
            file_path="src/services/user_service.py",
            code_content="class UserService:\n    def create_user(self, data):\n        pass\n    def get_user(self, user_id):\n        pass",
            symbol_name="UserService",
            node_type=NodeType.CLASS,
            start_line=10,
            end_line=120,
            language="python",
            chunk_type=ChunkType.CLASS_SKELETON,
            metadata={
                "summary": "用户服务类，处理用户创建、查询、更新等业务逻辑",
                "concepts": ["Service 层", "DTO", "事务管理"],
                "pagerank": 0.72,
                "importance_level": "critical",
                "final_score": 0.78,
            },
        ),
        CodeChunk(
            chunk_id="src/models/user.py#User#5-80",
            file_path="src/models/user.py",
            code_content="class User:\n    id: int\n    name: str\n    email: str",
            symbol_name="User",
            node_type=NodeType.CLASS,
            start_line=5,
            end_line=80,
            language="python",
            chunk_type=ChunkType.CLASS_SKELETON,
            metadata={
                "summary": "用户数据模型，定义用户实体的属性和关系",
                "concepts": ["ORM", "数据模型", "字段验证"],
                "pagerank": 0.65,
                "importance_level": "high",
                "final_score": 0.70,
            },
        ),
        CodeChunk(
            chunk_id="src/controllers/user_controller.py#UserController#15-90",
            file_path="src/controllers/user_controller.py",
            code_content="class UserController:\n    def create(self, request):\n        pass\n    def get(self, request):\n        pass",
            symbol_name="UserController",
            node_type=NodeType.CLASS,
            start_line=15,
            end_line=90,
            language="python",
            chunk_type=ChunkType.CLASS_SKELETON,
            metadata={
                "summary": "用户控制器，处理 HTTP 请求并返回响应",
                "concepts": ["REST API", "Controller", "请求验证"],
                "pagerank": 0.58,
                "importance_level": "high",
                "final_score": 0.65,
            },
        ),
        CodeChunk(
            chunk_id="src/utils/jwt_helper.py#generate_token#20-45",
            file_path="src/utils/jwt_helper.py",
            code_content="def generate_token(user_id):\n    pass",
            symbol_name="generate_token",
            node_type=NodeType.FUNCTION,
            start_line=20,
            end_line=45,
            language="python",
            chunk_type=ChunkType.FUNCTION_COMPLETE,
            metadata={
                "summary": "生成 JWT Token 用于用户认证",
                "concepts": ["JWT", "认证", "Token 过期"],
                "pagerank": 0.45,
                "importance_level": "medium",
                "final_score": 0.50,
            },
        ),
        CodeChunk(
            chunk_id="src/database/connection.py#DBConnection#1-60",
            file_path="src/database/connection.py",
            code_content="class DBConnection:\n    def connect(self):\n        pass\n    def close(self):\n        pass",
            symbol_name="DBConnection",
            node_type=NodeType.CLASS,
            start_line=1,
            end_line=60,
            language="python",
            chunk_type=ChunkType.CLASS_SKELETON,
            metadata={
                "summary": "数据库连接管理类，负责建立和关闭连接",
                "concepts": ["连接池", "数据库驱动", "资源管理"],
                "pagerank": 0.52,
                "importance_level": "high",
                "final_score": 0.58,
            },
        ),
    ]
    
    edges = [
        DependencyEdge(
            source_id="src/controllers/user_controller.py#UserController#15-90",
            target_id="src/services/user_service.py#UserService#10-120",
            edge_type=EdgeType.CALLS,
        ),
        DependencyEdge(
            source_id="src/services/user_service.py#UserService#10-120",
            target_id="src/models/user.py#User#5-80",
            edge_type=EdgeType.REFERENCES,
        ),
        DependencyEdge(
            source_id="src/services/user_service.py#UserService#10-120",
            target_id="src/utils/jwt_helper.py#generate_token#20-45",
            edge_type=EdgeType.CALLS,
        ),
        DependencyEdge(
            source_id="src/main.py#App#1-50",
            target_id="src/controllers/user_controller.py#UserController#15-90",
            edge_type=EdgeType.CONTAINS,
        ),
        DependencyEdge(
            source_id="src/main.py#App#1-50",
            target_id="src/database/connection.py#DBConnection#1-60",
            edge_type=EdgeType.CALLS,
        ),
    ]
    
    files_info = [
        FileInfo(file_path="src/main.py", language="python", total_lines=50),
        FileInfo(file_path="src/services/user_service.py", language="python", total_lines=120),
        FileInfo(file_path="src/models/user.py", language="python", total_lines=80),
        FileInfo(file_path="src/controllers/user_controller.py", language="python", total_lines=90),
        FileInfo(file_path="src/utils/jwt_helper.py", language="python", total_lines=45),
        FileInfo(file_path="src/database/connection.py", language="python", total_lines=60),
    ]
    
    project = ParsedProject(
        project_path="src",
        language="python",
        chunks=chunks,
        edges=edges,
        files=files_info,
        total_chunks=len(chunks),
    )
    
    return project


async def test_knowledge_augmenter():
    """测试知识增强器功能"""
    from app.utils.doc_generation_engine import KnowledgeAugmenter
    
    logger.info("=" * 80)
    logger.info("测试 1: 知识增强器 (KnowledgeAugmenter)")
    logger.info("=" * 80)
    
    augmenter = KnowledgeAugmenter()
    
    project = create_mock_project()
    
    logger.info("正在为项目中的概念生成解释...")
    explanations = await augmenter.augment_concepts(project)
    
    logger.info(f"生成的概念解释数量: {len(explanations)}")
    
    for concept, explanation in list(explanations.items())[:3]:
        logger.info(f"  - {concept}: {explanation[:50]}...")
    
    logger.info("测试缓存读取功能...")
    jwt_explanation = augmenter.get_concept_explanation("JWT")
    if jwt_explanation:
        logger.info(f"  ✓ 从缓存读取 JWT 解释: {jwt_explanation[:50]}...")
    else:
        logger.warning("  ✗ 未找到 JWT 的缓存解释")
    
    logger.info("✓ 知识增强器测试完成\n")


async def test_document_generation():
    """测试文档生成引擎功能"""
    from app.utils.doc_generation_engine import DocumentGenerationEngine
    
    logger.info("=" * 80)
    logger.info("测试 2: 文档生成引擎 (DocumentGenerationEngine)")
    logger.info("=" * 80)
    
    engine = DocumentGenerationEngine()
    
    project = create_mock_project()
    
    output_dir = str(project_root / "tests" / "results" / "test_docs")
    
    logger.info(f"输出目录: {output_dir}")
    
    try:
        result_path = await engine.generate_docs(project, output_dir)
        
        logger.info(f"文档生成完成: {result_path}")
        
        expected_files = [
            "00_Project_Overview.md",
            "01_Core_Architecture.md",
            "03_Critical_Flows.md",
        ]
        
        expected_dirs = [
            "02_Modules",
        ]
        
        logger.info("验证输出文件结构...")
        
        for file_name in expected_files:
            file_path = Path(output_dir) / file_name
            if file_path.exists():
                content = file_path.read_text(encoding='utf-8')
                logger.info(f"  ✓ {file_name} ({len(content)} 字符)")
            else:
                logger.warning(f"  ✗ {file_name} 不存在")
        
        for dir_name in expected_dirs:
            dir_path = Path(output_dir) / dir_name
            if dir_path.exists():
                module_files = list(dir_path.glob("*.md"))
                logger.info(f"  ✓ {dir_name}/ ({len(module_files)} 个文件)")
            else:
                logger.warning(f"  ✗ {dir_name}/ 不存在")
        
        logger.info("✓ 文档生成引擎测试完成\n")
        
    except Exception as e:
        logger.error(f"文档生成测试失败: {e}", exc_info=True)


async def main():
    """运行所有测试"""
    logger.info("开始文档生成引擎测试套件\n")
    
    try:
        await test_knowledge_augmenter()
    except Exception as e:
        logger.error(f"知识增强器测试失败: {e}", exc_info=True)
    
    try:
        await test_document_generation()
    except Exception as e:
        logger.error(f"文档生成引擎测试失败: {e}", exc_info=True)
    
    logger.info("=" * 80)
    logger.info("测试套件执行完成！")
    logger.info("=" * 80)


if __name__ == "__main__":
    asyncio.run(main())
