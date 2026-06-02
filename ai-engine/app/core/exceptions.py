"""
全局异常处理
类似 Java 的 @ControllerAdvice + GlobalExceptionHandler
"""
import logging
from typing import Any, Dict

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

# 配置日志
logger = logging.getLogger(__name__)


class BusinessException(Exception):
    """
    业务异常
    类似 Java 的 BusinessException
    """
    def __init__(self, message: str, code: int = 500):
        self.message = message
        self.code = code
        super().__init__(self.message)


class ValidationException(Exception):
    """
    参数校验异常
    类似 Java 的 ValidationException
    """
    def __init__(self, message: str):
        self.message = message
        self.code = 400
        super().__init__(self.message)


class NotFoundException(Exception):
    """
    资源不存在异常
    """
    def __init__(self, message: str):
        self.message = message
        self.code = 404
        super().__init__(self.message)


def create_error_response(message: str, code: int = 500, data: Any = None) -> Dict:
    """
    创建标准错误响应格式
    类似 Java 的 Result.error()
    """
    return {
        "code": code,
        "message": message,
        "data": data,
        "success": False
    }


def register_exception_handlers(app: FastAPI):
    """
    注册全局异常处理器
    """
    
    @app.exception_handler(BusinessException)
    async def business_exception_handler(request: Request, exc: BusinessException):
        """处理业务异常"""
        logger.error(f"业务异常: {exc.message}")
        return JSONResponse(
            status_code=status.HTTP_200_OK,
            content=create_error_response(exc.message, exc.code)
        )
    
    @app.exception_handler(ValidationException)
    async def validation_exception_handler(request: Request, exc: ValidationException):
        """处理参数校验异常"""
        logger.error(f"参数校验异常: {exc.message}")
        return JSONResponse(
            status_code=status.HTTP_200_OK,
            content=create_error_response(exc.message, exc.code)
        )
    
    @app.exception_handler(NotFoundException)
    async def not_found_exception_handler(request: Request, exc: NotFoundException):
        """处理资源不存在异常"""
        logger.error(f"资源不存在: {exc.message}")
        return JSONResponse(
            status_code=status.HTTP_200_OK,
            content=create_error_response(exc.message, exc.code)
        )
    
    @app.exception_handler(Exception)
    async def global_exception_handler(request: Request, exc: Exception):
        """处理所有未捕获的异常"""
        logger.error(f"系统异常: {str(exc)}", exc_info=True)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=create_error_response(
                "系统内部错误，请稍后重试",
                500
            )
        )
