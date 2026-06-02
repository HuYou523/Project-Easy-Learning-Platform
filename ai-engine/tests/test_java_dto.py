"""
java_dto.py 防腐层模型的单元测试

测试覆盖：
1. Happy Path：合法数据实例化 + 嵌套列表长度断言
2. 默认值：status 自动填充为 "success"
3. 必填项缺失：缺少 chunkTitle 时 ValidationError 拦截
4. 类型错误：startLine 传入非数字字符串时 ValidationError 拦截
"""

import pytest
from pydantic import ValidationError

from app.models.java_dto import (
    FileChunkOutput,
    FileFaqOutput,
    FileSummaryOutput,
    JavaCallbackPayload,
)


class TestValidPayloadCreation:
    """快乐路径：合法数据实例化"""

    def test_valid_payload_creation(self):
        chunk = FileChunkOutput(
            chunkTitle="用户认证校验",
            explanation="调用 AuthService 验证用户凭证",
            startLine=15,
            endLine=28,
            beginnerTrap="注意 JWT 令牌的过期时间校验",
            isCoreLogic=True,
        )
        summary = FileSummaryOutput(
            moduleName="用户认证模块",
            oneLineSummary="处理用户登录和令牌签发",
            lifeAnalogy="就像小区门禁系统，验证身份后才放行",
        )
        faq = FileFaqOutput(
            question="@RequestBody 和 @RequestParam 有什么区别？",
            answer="@RequestBody 从请求体读取 JSON，@RequestParam 从 URL 查询参数读取",
        )
        payload = JavaCallbackPayload(
            filePath="src/main/java/com/example/controller/UserController.java",
            fileList=[
                {
                    "filePath": "src/main/java/com/example/controller/UserController.java",
                    "role": "controller",
                    "importanceLevel": "高",
                }
            ],
            chunkList=[chunk],
            summaryList=[summary],
            faqList=[faq, faq],
        )

        assert payload.filePath == "src/main/java/com/example/controller/UserController.java"
        assert len(payload.chunkList) == 1
        assert len(payload.faqList) == 2
        assert payload.chunkList[0].chunkTitle == "用户认证校验"
        assert payload.summaryList[0].moduleName == "用户认证模块"
        assert payload.faqList[0].question.startswith("@RequestBody")


class TestDefaultStatusValue:
    """默认值测试：status 自动填充"""

    def test_default_status_value(self):
        payload = JavaCallbackPayload()
        assert payload.status == "success"

    def test_default_empty_lists(self):
        payload = JavaCallbackPayload()
        assert payload.chunkList == []
        assert payload.summaryList == []
        assert payload.faqList == []
        assert payload.fileList == []

    def test_default_beginner_trap(self):
        chunk = FileChunkOutput(
            chunkTitle="测试块",
            explanation="测试解释",
            startLine=1,
            endLine=5,
        )
        assert chunk.beginnerTrap == ""

    def test_default_is_core_logic(self):
        chunk = FileChunkOutput(
            chunkTitle="测试块",
            explanation="测试解释",
            startLine=1,
            endLine=5,
        )
        assert chunk.isCoreLogic is True


class TestMissingRequiredFields:
    """必填项缺失拦截"""

    def test_missing_chunk_title(self):
        with pytest.raises(ValidationError) as exc_info:
            FileChunkOutput(
                explanation="测试解释",
                startLine=1,
                endLine=5,
            )
        errors = exc_info.value.errors()
        field_names = [e["loc"][0] for e in errors]
        assert "chunkTitle" in field_names

    def test_missing_explanation(self):
        with pytest.raises(ValidationError) as exc_info:
            FileChunkOutput(
                chunkTitle="测试块",
                startLine=1,
                endLine=5,
            )
        errors = exc_info.value.errors()
        field_names = [e["loc"][0] for e in errors]
        assert "explanation" in field_names

    def test_missing_start_line(self):
        with pytest.raises(ValidationError) as exc_info:
            FileChunkOutput(
                chunkTitle="测试块",
                explanation="测试解释",
                endLine=5,
            )
        errors = exc_info.value.errors()
        field_names = [e["loc"][0] for e in errors]
        assert "startLine" in field_names

    def test_missing_module_name_in_summary(self):
        with pytest.raises(ValidationError) as exc_info:
            FileSummaryOutput(
                oneLineSummary="测试",
                lifeAnalogy="测试",
            )
        errors = exc_info.value.errors()
        field_names = [e["loc"][0] for e in errors]
        assert "moduleName" in field_names

    def test_missing_question_in_faq(self):
        with pytest.raises(ValidationError) as exc_info:
            FileFaqOutput(answer="测试答案")
        errors = exc_info.value.errors()
        field_names = [e["loc"][0] for e in errors]
        assert "question" in field_names


class TestTypeCoercionAndValidation:
    """类型错误拦截 + 业务规则校验"""

    def test_start_line_with_non_numeric_string(self):
        with pytest.raises(ValidationError) as exc_info:
            FileChunkOutput(
                chunkTitle="测试块",
                explanation="测试解释",
                startLine="abc",
                endLine=5,
            )
        errors = exc_info.value.errors()
        assert any(e["loc"][0] == "startLine" for e in errors)

    def test_end_line_less_than_start_line(self):
        with pytest.raises(ValidationError) as exc_info:
            FileChunkOutput(
                chunkTitle="测试块",
                explanation="测试解释",
                startLine=20,
                endLine=10,
            )
        assert "endLine" in str(exc_info.value) or "startLine" in str(exc_info.value)

    def test_invalid_status_value(self):
        with pytest.raises(ValidationError) as exc_info:
            JavaCallbackPayload(status="pending")
        errors = exc_info.value.errors()
        assert any(e["loc"][0] == "status" for e in errors)

    def test_start_line_zero(self):
        with pytest.raises(ValidationError) as exc_info:
            FileChunkOutput(
                chunkTitle="测试块",
                explanation="测试解释",
                startLine=0,
                endLine=5,
            )
        errors = exc_info.value.errors()
        assert any(e["loc"][0] == "startLine" for e in errors)

    def test_empty_chunk_title(self):
        with pytest.raises(ValidationError) as exc_info:
            FileChunkOutput(
                chunkTitle="",
                explanation="测试解释",
                startLine=1,
                endLine=5,
            )
        errors = exc_info.value.errors()
        field_names = [e["loc"][0] for e in errors]
        assert "chunkTitle" in field_names

    def test_one_line_summary_too_long(self):
        with pytest.raises(ValidationError) as exc_info:
            FileSummaryOutput(
                moduleName="测试模块",
                oneLineSummary="这" * 61,
                lifeAnalogy="测试类比",
            )
        errors = exc_info.value.errors()
        assert any(e["loc"][0] == "oneLineSummary" for e in errors)
