"""
Mock 数据层 — 用于开发阶段脱离真实基座进行测试

本模块提供三个核心 Mock 数据：
1. MOCK_AST_USER_CONTROLLER：模拟 SemanticChunker 对一个 Java UserController 的解析输出
2. MOCK_TECH_DOC_SPRING：模拟 ChromaDB 检索返回的 @RestController 技术解释文档（Markdown）
3. MOCK_DEPENDENCY_GRAPH：模拟 AST 依赖图查询返回的代码调用链说明

设计原则：
- 数据结构必须与 DocGenerationState.ast_data 的约定一致
- 字段命名与 SemanticChunker 的 ParsedProject 输出对齐
- MOCK_TECH_DOC_SPRING 使用 Markdown 格式，模拟真实知识库文档的输出形态
- 当真实基座接入后，只需替换 tools.py 中的数据源即可，无需改动 Agent 逻辑
"""

from __future__ import annotations

from typing import Any, Dict

MOCK_AST_USER_CONTROLLER: Dict[str, Any] = {
    "project_path": "/projects/spring-demo",
    "language": "java",
    "package_name": "com.example.controller",
    "imports": [
        "org.springframework.web.bind.annotation.RestController",
        "org.springframework.web.bind.annotation.RequestMapping",
        "org.springframework.web.bind.annotation.PostMapping",
        "org.springframework.web.bind.annotation.RequestBody",
        "org.springframework.http.ResponseEntity",
        "org.springframework.beans.factory.annotation.Autowired",
        "com.example.service.AuthService",
        "com.example.dto.LoginRequest",
        "com.example.dto.LoginResponse",
    ],
    "chunks": [
        {
            "chunk_id": "UserController#UserController_1-30",
            "file_path": "src/main/java/com/example/controller/UserController.java",
            "symbol_name": "UserController",
            "node_type": "class",
            "start_line": 1,
            "end_line": 30,
            "modifiers": ["public"],
            "class_name": None,
            "parameters": [],
            "return_type": "",
            "calls": ["authService.authenticate"],
            "doc_comment": "用户认证控制器，处理登录和令牌签发",
            "metadata": {
                "extends": None,
                "implements": [],
                "annotations": ["@RestController", "@RequestMapping"],
            },
        },
        {
            "chunk_id": "UserController#login_15-28",
            "file_path": "src/main/java/com/example/controller/UserController.java",
            "symbol_name": "login",
            "node_type": "method",
            "start_line": 15,
            "end_line": 28,
            "modifiers": ["public"],
            "class_name": "UserController",
            "parameters": ["LoginRequest request"],
            "return_type": "ResponseEntity<LoginResponse>",
            "calls": ["authService.authenticate"],
            "doc_comment": "用户登录接口，验证凭证并签发 JWT 令牌",
            "metadata": {
                "annotations": ["@PostMapping", "@RequestBody"],
                "http_method": "POST",
                "api_path": "/api/auth/login",
            },
        },
    ],
    "edges": [
        {
            "source_id": "UserController#login_15-28",
            "target_id": "AuthService#authenticate",
            "edge_type": "calls",
            "weight": 1.0,
            "metadata": {"call_line": 21},
        },
        {
            "source_id": "UserController",
            "target_id": "AuthService",
            "edge_type": "references",
            "weight": 0.8,
            "metadata": {"relation": "依赖注入"},
        },
    ],
    "classes": [
        {
            "name": "UserController",
            "node_type": "class",
            "file_path": "src/main/java/com/example/controller/UserController.java",
            "start_line": 1,
            "end_line": 30,
            "modifiers": ["public"],
            "extends": None,
            "implements": [],
            "method_names": ["login"],
            "fields": [
                {
                    "name": "authService",
                    "type": "AuthService",
                    "modifiers": ["private", "final"],
                },
            ],
        },
    ],
    "stats": {
        "total_chunks": 2,
        "total_edges": 2,
        "total_classes": 1,
    },
}

MOCK_TECH_DOC_SPRING: str = """\
## @RestController 注解详解

### 一句话解释

`@RestController` 是 Spring 4.0 引入的**组合注解**，等价于 `@Controller` + `@ResponseBody` 的合体。
它标记的类中所有方法的返回值都会**自动序列化为 JSON/XML**，无需在每个方法上重复添加 `@ResponseBody`。

### 生活类比

就像餐厅的**自动出餐口**——厨师（Controller 方法）做好菜后，不需要每次都手动打包（`@ResponseBody`），
出餐口会自动把菜品装盒递给顾客（浏览器）。

### 底层原理

1. **注册阶段**：Spring 容器扫描到 `@RestController` 后，将该类注册为 Bean，并标记为 Web 控制器。
2. **请求映射**：`@RequestMapping`（或其派生注解 `@GetMapping` / `@PostMapping`）将 HTTP 请求路径绑定到具体方法。
3. **返回值处理**：`@ResponseBody` 触发 `HttpMessageConverter`，默认使用 `MappingJackson2HttpMessageConverter`
   将返回对象序列化为 JSON 写入 `HttpServletResponse`。

### 初学者常见陷阱

| 陷阱 | 说明 |
|------|------|
| 重复加 `@ResponseBody` | 在 `@RestController` 类的方法上又加了 `@ResponseBody`，不会报错但完全多余 |
| 误用于页面渲染 | `@RestController` 只返回数据，不能渲染 JSP/Thymeleaf 模板 |
| 缺少 Jackson 依赖 | 忘记引入 `jackson-databind`，返回对象时报 `406 Not Acceptable` |

### 与 @Controller 的区别

| 特性 | `@Controller` | `@RestController` |
|------|---------------|-------------------|
| 默认返回处理 | 解析为视图名（View Name） | 直接写入响应体（Response Body） |
| 典型用途 | 传统 MVC 页面渲染 | RESTful API |
| 是否需要 `@ResponseBody` | 需要手动添加 | 自动生效 |

> **提示**：如果在 `@Controller` 类的每个方法上都加了 `@ResponseBody`，
> 那效果等同于直接使用 `@RestController`，建议直接改用后者以减少样板代码。

### 相关注解

`@Controller` · `@ResponseBody` · `@RequestMapping` · `@GetMapping` · `@PostMapping` · `@RequestBody`
"""

MOCK_DEPENDENCY_GRAPH: str = """\
## UserController 依赖关系图

### 直接依赖

| 被依赖类 | 注入方式 | 调用位置 | 调用方法 |
|----------|----------|----------|----------|
| AuthService | 构造函数注入 | login() 第 21 行 | authenticate(LoginRequest) |

### 间接依赖（二跳）

| 路径 | 说明 |
|------|------|
| AuthService → UserRepository | AuthService 通过 UserRepository 查询用户信息 |
| AuthService → PasswordEncoder | AuthService 使用 PasswordEncoder 验证密码哈希 |
| AuthService → JwtUtils | 认证成功后调用 JwtUtils.generateToken() 签发令牌 |

### 调用链路

```
UserController.login(request)
  └─→ AuthService.authenticate(request)
        ├─→ UserRepository.findByUsername(username)    // 查询用户
        ├─→ PasswordEncoder.matches(raw, encoded)      // 校验密码
        └─→ JwtUtils.generateToken(userDetails)         // 签发 JWT
```

### 层级定位

UserController 位于 **Controller 层**（最外层），职责是：
1. 接收 HTTP 请求并提取参数
2. 委托 Service 层（AuthService）处理业务逻辑
3. 将业务结果封装为 `ResponseEntity` 返回给客户端

它**不直接操作数据库**，所有数据访问都通过 Service 层间接完成。
"""
