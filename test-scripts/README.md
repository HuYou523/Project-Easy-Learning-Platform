# 项目启动指南

本文档说明如何启动项目的各个服务组件。

---

##  1. Redis 服务启动

Redis 用于 Token 管理和缓存。

### Windows 环境

```powershell
# 方式一：使用 Docker（推荐）
docker run -d --name redis -p 6379:6379 -e REDIS_PASSWORD=123456 redis:latest

# 方式二：本地 Redis 服务
redis-server.exe --requirepass 123456
```

### 验证 Redis 连接

```powershell
redis-cli -h localhost -p 6379 -a 123456 ping
# 预期输出: PONG
```

---

## ☕ 2. Java 后端启动

Spring Boot 后端服务，端口 **8080**。

### 前置要求

- JDK 17+
- Maven 或使用 Maven Wrapper

### 启动命令

```powershell
# 进入后端目录
cd g:\Ai_Project\projectStudyHelper\backend\easy_study_demo

# 方式一：使用 Maven Wrapper（推荐，无需安装 Maven）
.\mvnw.cmd spring-boot:run

# 方式二：使用 Maven（如果已安装）
mvn spring-boot:run

# 方式三：先打包再运行
.\mvnw.cmd clean package -DskipTests
java -jar target/easy_study_demo-0.0.1-SNAPSHOT.jar
```

### 验证服务

```powershell
curl http://localhost:8080/actuator/health
# 或访问 Swagger UI
start http://localhost:8080/swagger-ui.html
```

---

## 🐍 3. Python AI 引擎启动

FastAPI + LangChain AI 引擎，端口 **8001**。

### 前置要求

- Python 3.10+
- Conda 环境 `hy`

### 启动命令

```powershell
# 激活 Conda 环境
conda activate hy

# 进入 AI 引擎目录
cd g:\Ai_Project\projectStudyHelper\ai-engine

# 安装依赖（首次运行或依赖更新时）
pip install -r requirements.txt

# 启动服务（开发模式，带热重载）
F:\Project\Anaconda3\.conda\envs\hy\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8001 --reload

# 生产模式（不带热重载）
# F:\Project\Anaconda3\.conda\envs\hy\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8001
```

### 验证服务

```powershell
curl http://localhost:8001/docs
# 预期输出: FastAPI Swagger UI HTML

# 检查健康状态
curl http://localhost:8001/api/v1/health
```

---

## 🔄 4. 完整启动流程（推荐顺序）

### Step 1: 启动 Redis

```powershell
docker run -d --name redis -p 6379:6379 -e REDIS_PASSWORD=123456 redis:latest
```

### Step 2: 启动 Java 后端（终端 1）

```powershell
cd g:\Ai_Project\projectStudyHelper\backend\easy_study_demo
.\mvnw.cmd spring-boot:run
```

### Step 3: 启动 Python AI 引擎（终端 2）

```powershell
conda activate hy
cd g:\Ai_Project\projectStudyHelper\ai-engine
F:\Project\Anaconda3\.conda\envs\hy\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8001 --reload
```

### Step 4: 验证所有服务

```powershell
# Redis
redis-cli -h localhost -p 6379 -a 123456 ping

# Java 后端
curl http://localhost:8080/swagger-ui.html

# Python AI 引擎
curl http://localhost:8001/docs
```

---

## 🧪 5. 测试验证

所有服务启动后，可运行测试脚本验证：

```powershell
cd g:\Ai_Project\projectStudyHelper\test-scripts

# 测试 SSE 流式接口（项目 18）
python test_sse_quick.py 18
```

---

## 📝 常用端口汇总

| 服务 | 端口 | 说明 |
|------|------|------|
| Java 后端 | 8080 | Spring Boot 主服务 |
| Python AI 引擎 | 8001 | FastAPI 服务 |
| Redis | 6379 | 缓存/Token 存储 |
| MySQL | 3307 | 数据库 |

---

## 🔧 常见问题

### Q: Java 后端启动失败，端口被占用

```powershell
# 查找占用端口的进程
netstat -ano | findstr :8080

# 终止进程（替换 <PID> 为实际进程ID）
taskkill /PID <PID> /F
```

### Q: Python AI 引擎启动失败，缺少模块

```powershell
# 激活正确的 conda 环境
conda activate hy

# 重新安装依赖
cd g:\Ai_Project\projectStudyHelper\ai-engine
pip install -r requirements.txt
```

### Q: Redis 连接失败

```powershell
# 检查 Redis 是否运行
docker ps | findstr redis

# 如果未运行，重新启动
docker start redis
```

---

## � 相关文件路径

```
g:\Ai_Project\projectStudyHelper\
├── backend\easy_study_demo\          # Java 后端
│   └── src\main\java\...
├── ai-engine\                        # Python AI 引擎
│   └── app\...
├── test-scripts\                     # 测试脚本
│   ├── test_sse_quick.py
│   └── README.md (本文件)
└── docker-compose.yaml                # Docker 配置
```
