"""
全局配置类

所有配置值从 .env 文件读取，config.py 仅定义字段类型和说明。
修改配置请直接编辑 .env 文件。

配置类层级：
- Settings：应用基础配置（服务器、CORS、LLM 通用、基础设施）
- AIConfig：LangGraph 多智能体专用配置（模型选择、温度、重试策略）

V1 专属配置（KE_* / VECTOR_* / DOCGEN_*）已从类型声明中移除。
由于 Settings 使用 extra="allow"，.env 中的对应值仍可通过属性访问，
但不再进行类型校验。V1 工具模块（app/utils/）如需迁移，请改用 AIConfig。
"""
import os
from functools import lru_cache
from typing import Any, Dict, List, Optional

from pydantic import Field
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """
    应用配置类
    从 .env 文件读取所有配置值
    """
    # 项目信息
    PROJECT_NAME: str
    VERSION: str
    DESCRIPTION: str

    # 服务器配置
    HOST: str
    PORT: int
    DEBUG: bool

    # CORS 配置
    ALLOWED_HOSTS: List[str]

    # ============================================================
    # LLM 通用配置（所有引擎共享）
    # ============================================================
    LLM_API_KEY: str
    LLM_BASE_URL: str
    LLM_DEFAULT_MODEL: str
    LLM_ENABLE_THINKING: bool = False

    # ============================================================
    # 基础设施配置
    # ============================================================
    PROJECT_STORAGE_PATH: str
    DOCGEN_OUTPUT_DIR: str

    # Redis 配置（用于 SSE Token 鉴权）
    REDIS_HOST: str
    REDIS_PORT: int
    REDIS_PASSWORD: str
    REDIS_TOKEN_PREFIX: str
    REDIS_DB: int

    # Java 后端回调地址
    JAVA_BACKEND_URL: str

    # 日志配置
    LOG_LEVEL: str

    class Config:
        env_file = [
            os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), ".env"),
            os.path.join(os.path.dirname(__file__), ".env"),
        ]
        env_file_encoding = "utf-8"
        case_sensitive = True
        extra = "allow"

    # ============================================================
    # 向后兼容属性（供 V1 工具模块使用）
    # ============================================================

    @property
    def OPENAI_API_KEY(self) -> str:
        return self.LLM_API_KEY

    @property
    def OPENAI_BASE_URL(self) -> str:
        return self.LLM_BASE_URL

    @property
    def OPENAI_MODEL(self) -> str:
        return self.LLM_DEFAULT_MODEL


@lru_cache()
def get_settings() -> Settings:
    """获取配置实例（单例模式）"""
    return Settings()


settings = get_settings()


class AIConfig(BaseSettings):
    """
    LangGraph 多智能体专用配置

    所有字段使用 AI_ 前缀，与 Settings 的 LLM_ 前缀隔离。
    在 .env 文件中以 AI_ 开头的环境变量会自动映射到此类。

    使用方式：
        from app.core.config import ai_settings
        model = ai_settings.planner_model

    设计原则：
    - 每个节点可独立指定模型和温度，便于 A/B 测试不同模型组合
    - max_critic_retry 控制评审重试上限，防止 writer↔critic 无限循环
    - 所有字段都有合理默认值，开箱即用
    """

    # ── Planner Agent 配置 ──
    # DashScope 兼容模式可用模型: qwen-flash / qwen-plus / qwen-max /
    #   qwen3-32b / qwen-coder-plus / deepseek-r1 / deepseek-v3 / qwq-32b
    planner_model: str = Field(
        default="qwen-flash",
        description="Planner 节点使用的模型，负责分析 AST 数据并生成文档计划 (DashScope 兼容模式)",
    )
    temperature_planner: float = Field(
        default=0.1,
        ge=0.0,
        le=2.0,
        description="Planner 温度，低温度保证计划的结构稳定性和一致性",
    )
    planner_max_tokens: int = Field(
        default=4096,
        ge=256,
        description="Planner 单次调用的最大 token 数",
    )

    # ── Researcher Agent 配置 ──
    researcher_model: str = Field(
        default="qwen-flash",
        description="Researcher 节点使用的模型，负责决策调用哪些工具检索上下文 (当前未直接使用，Researcher 借 fast_llm 做裁判)",
    )
    temperature_researcher: float = Field(
        default=0.2,
        ge=0.0,
        le=2.0,
        description="Researcher 温度，略高于 Planner 以允许工具选择的多样性",
    )
    researcher_max_tokens: int = Field(
        default=2048,
        ge=256,
        description="Researcher 单次调用的最大 token 数",
    )

    # ── Self-RAG 裁判模型配置 ──
    fast_llm_model: str = Field(
        default="qwen-flash",
        description="Self-RAG 裁判模型，评估检索质量 + 蒸馏上下文 + 生成改进搜索词，快速模型",
    )
    temperature_fast_llm: float = Field(
        default=0.0,
        ge=0.0,
        le=2.0,
        description="裁判模型温度，必须为 0 以保证评估结果的一致性和确定性",
    )
    fast_llm_max_tokens: int = Field(
        default=512,
        ge=128,
        description="裁判模型单次调用的最大 token 数，评估结果为简短 JSON 无需太大",
    )
    max_retrieval_retry: int = Field(
        default=3,
        ge=1,
        le=5,
        description="Self-RAG 检索重试上限，裁判判定资料不足时最多重新检索的次数",
    )

    # ── SAG 摘要生成器配置（轻量模型，用于代码块结构化摘要） ──
    sag_model: str = Field(
        default="qwen-flash",
        description="SAG 摘要生成模型，轻量快速模型，仅用于生成单行结构化代码摘要",
    )
    temperature_sag: float = Field(
        default=0.0,
        ge=0.0,
        le=2.0,
        description="SAG 温度，必须为 0 以保证摘要的确定性输出",
    )
    sag_max_tokens: int = Field(
        default=256,
        ge=64,
        description="SAG 单次调用的最大 token 数，单行结构化摘要无需太大",
    )

    # ── Writer Agent 配置 ──
    writer_model: str = Field(
        default="qwen-plus",
        description="Writer 节点使用的模型，负责生成教科书级代码解析草稿",
    )
    temperature_writer: float = Field(
        default=0.7,
        ge=0.0,
        le=2.0,
        description="Writer 温度，较高温度让解释更自然、类比更丰富",
    )
    writer_max_tokens: int = Field(
        default=8192,
        ge=512,
        description="Writer 单次调用的最大 token 数，草稿内容较长",
    )

    # ── Critic Agent 配置 ──
    critic_model: str = Field(
        default="qwen-flash",
        description="Critic 节点使用的模型，负责结构化质量评审（with_structured_output）",
    )
    temperature_critic: float = Field(
        default=0.1,
        ge=0.0,
        le=2.0,
        description="Critic 温度，低温度保证评审标准的一致性",
    )
    critic_max_tokens: int = Field(
        default=2048,
        ge=256,
        description="Critic 单次调用的最大 token 数",
    )

    # ── Extractor Agent 配置 (防腐层) ──
    extractor_model: str = Field(
        default="qwen-plus",
        description="Extractor 节点使用的模型，将 Markdown 映射为 JavaCallbackPayload JSON（with_structured_output + fallback）",
    )
    temperature_extractor: float = Field(
        default=0.0,
        ge=0.0,
        le=2.0,
        description="Extractor 温度，必须严格设为 0，以消除随机性，保证 JSON 结构 100% 稳定",
    )
    extractor_max_tokens: int = Field(
        default=8192,
        ge=512,
        description="Extractor 单次调用的最大 token 数。因为要输出包含完整逻辑块和 FAQ 的长 JSON 数组，必须设置足够大",
    )

    # ── 全局控制参数 ──
    max_critic_retry: int = Field(
        default=2,
        ge=1,
        le=5,
        description="writer↔critic 循环的最大重试次数。宽容评审 + 2 次上限 = 最快收敛",
    )
    enable_thinking: bool = Field(
        default=False,
        description="是否启用模型的思考模式（如 DeepSeek-R1 / QwQ 的 <think/> 标签）",
    )
    debug_trace: bool = Field(
        default=False,
        description="是否启用节点级调试 Trace 落盘（将每次节点执行后的裁剪状态写入 storage/debug_traces/ 目录）",
    )

    # ── LLM 连接配置（复用 Settings 的 API Key 和 Base URL）──
    ai_api_key: str = Field(
        default="",
        description="AI Agent 专用 API Key，为空时自动回退到 LLM_API_KEY",
    )
    ai_base_url: str = Field(
        default="",
        description="AI Agent 专用 Base URL，为空时自动回退到 LLM_BASE_URL",
    )

    class Config:
        env_prefix = "AI_"
        env_file = [
            os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), ".env"),
        ]
        env_file_encoding = "utf-8"
        case_sensitive = False
        extra = "allow"

    @property
    def effective_api_key(self) -> str:
        """获取有效的 API Key，优先使用 AI_ 专用，回退到通用 LLM_"""
        if self.ai_api_key:
            return self.ai_api_key
        return settings.LLM_API_KEY

    @property
    def effective_base_url(self) -> str:
        """获取有效的 Base URL，优先使用 AI_ 专用，回退到通用 LLM_"""
        if self.ai_base_url:
            return self.ai_base_url
        return settings.LLM_BASE_URL


@lru_cache()
def get_ai_settings() -> AIConfig:
    """获取 AI 配置实例（单例模式）"""
    return AIConfig()


ai_settings = get_ai_settings()
