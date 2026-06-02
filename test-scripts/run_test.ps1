# SSE 流式接口测试脚本
# PowerShell 版本

param(
    [Parameter(Mandatory=$true)]
    [int]$ProjectId
)

$ErrorActionPreference = "Stop"

Write-Host "========================================" -ForegroundColor Cyan
Write-Host "SSE 流式接口测试脚本" -ForegroundColor Cyan
Write-Host "========================================" -ForegroundColor Cyan
Write-Host ""

Write-Host "项目 ID: $ProjectId" -ForegroundColor Gray
Write-Host ""

# Step 1: 检查 Python 环境
Write-Host "[Step 1] 检查 Python 环境..." -ForegroundColor Yellow

try {
    $pythonVersion = python --version 2>&1
    Write-Host "✅ Python 环境: $pythonVersion" -ForegroundColor Green
} catch {
    Write-Host "❌ Python 未安装或未添加到 PATH" -ForegroundColor Red
    exit 1
}

# Step 2: 检查依赖包
Write-Host ""
Write-Host "[Step 2] 检查依赖包..." -ForegroundColor Yellow

$packages = @("requests", "redis")

foreach ($package in $packages) {
    $installed = pip show $package 2>$null
    
    if (-not $installed) {
        Write-Host "⚠️  $package 包未安装，正在安装..." -ForegroundColor Yellow
        pip install $package
    }
}

Write-Host "✅ 依赖包已就绪" -ForegroundColor Green

# Step 3: 运行测试
Write-Host ""
Write-Host "[Step 3] 运行测试..." -ForegroundColor Yellow
Write-Host "========================================" -ForegroundColor Gray
Write-Host ""

try {
    python test_sse_flow.py $ProjectId
    
    if ($LASTEXITCODE -eq 0) {
        Write-Host ""
        Write-Host "✅ 测试成功" -ForegroundColor Green
        exit 0
    } else {
        Write-Host ""
        Write-Host "❌ 测试失败" -ForegroundColor Red
        exit 1
    }
} catch {
    Write-Host ""
    Write-Host "❌ 测试失败: $_" -ForegroundColor Red
    exit 1
}
