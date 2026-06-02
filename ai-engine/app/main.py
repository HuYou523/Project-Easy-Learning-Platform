"""
AI Engine 启动入口
"""
import os

os.environ["TRANSFORMERS_NO_ADVISORY_WARNINGS"] = "1"

import warnings

warnings.filterwarnings("ignore", message="None of PyTorch, TensorFlow")

import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.endpoints.chat import router as chat_router
from app.api.v1.endpoints.project import router as project_router
from app.core.config import settings
from app.core.exceptions import register_exception_handlers


def create_application() -> FastAPI:
    application = FastAPI(
        title=settings.PROJECT_NAME,
        version=settings.VERSION,
        description=settings.DESCRIPTION,
        docs_url="/docs",
        redoc_url="/redoc",
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.ALLOWED_HOSTS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    application.include_router(
        project_router,
        prefix="/api/v1",
    )

    application.include_router(
        chat_router,
        prefix="/api/v1",
    )

    register_exception_handlers(application)

    return application


app = create_application()


@app.get("/health")
async def health_check():
    return {"status": "healthy", "service": settings.PROJECT_NAME}


if __name__ == "__main__":
    uvicorn.run(
        "app.main:app",
        host=settings.HOST,
        port=settings.PORT,
        reload=settings.DEBUG,
        log_level="info",
    )
