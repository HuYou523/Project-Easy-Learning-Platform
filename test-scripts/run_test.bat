@echo off
chcp 65001 >nul
echo ========================================
echo SSE 流式接口测试脚本
echo ========================================
echo.

if "%~1"=="" (
    echo 使用方法: run_test.bat ^<project_id^>
    echo 示例: run_test.bat 19
    exit /b 1
)

set PROJECT_ID=%~1

echo 项目 ID: %PROJECT_ID%
echo.

echo [Step 1] 检查 Python 环境...
python --version >nul 2>&1
if errorlevel 1 (
    echo ❌ Python 未安装或未添加到 PATH
    exit /b 1
)
echo ✅ Python 环境正常

echo.
echo [Step 2] 检查依赖包...
pip show requests >nul 2>&1
if errorlevel 1 (
    echo ⚠️  requests 包未安装，正在安装...
    pip install requests
)

pip show redis >nul 2>&1
if errorlevel 1 (
    echo ⚠️  redis 包未安装，正在安装...
    pip install redis
)
echo ✅ 依赖包已就绪

echo.
echo [Step 3] 运行测试...
echo ========================================
echo.

python test_sse_flow.py %PROJECT_ID%

if errorlevel 1 (
    echo.
    echo ❌ 测试失败
    exit /b 1
) else (
    echo.
    echo ✅ 测试成功
    exit /b 0
)
