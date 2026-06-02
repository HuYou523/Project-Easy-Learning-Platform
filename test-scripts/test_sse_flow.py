"""
SSE 流式接口完整测试脚本
测试流程：
1. 生成 SSE Token
2. 验证 Redis Token
3. 测试 SSE 流式接口
4. 验证文档生成
"""

import requests
import json
import time
import os
import sys
from typing import Optional, Dict, Any


class SSEFlowTester:
    """SSE 流程测试器"""
    
    def __init__(self, java_backend_url: str = "http://localhost:8080", 
                 python_engine_url: str = "http://localhost:8000",
                 redis_host: str = "localhost",
                 redis_port: int = 6379,
                 redis_password: str = "123456"):
        self.java_backend_url = java_backend_url
        self.python_engine_url = python_engine_url
        self.redis_host = redis_host
        self.redis_port = redis_port
        self.redis_password = redis_password
        self.token = None
        self.project_id = None
        
    def print_step(self, step: str, message: str):
        """打印步骤信息"""
        print(f"\n{'='*60}")
        print(f"[{step}] {message}")
        print(f"{'='*60}")
        
    def print_success(self, message: str):
        """打印成功信息"""
        print(f"✅ {message}")
        
    def print_error(self, message: str):
        """打印错误信息"""
        print(f"❌ {message}")
        
    def print_info(self, message: str):
        """打印信息"""
        print(f"   {message}")
        
    def test_java_backend_health(self) -> bool:
        """测试 Java 后端健康状态"""
        self.print_step("Step 0", "测试 Java 后端健康状态")
        
        try:
            response = requests.get(f"{self.java_backend_url}/api/v1/test/db-connection", timeout=5)
            if response.status_code == 200:
                self.print_success("Java 后端运行正常")
                return True
            else:
                self.print_error(f"Java 后端响应异常: {response.status_code}")
                return False
        except Exception as e:
            self.print_error(f"Java 后端连接失败: {str(e)}")
            return False
            
    def test_python_engine_health(self) -> bool:
        """测试 Python AI 引擎健康状态"""
        self.print_step("Step 0", "测试 Python AI 引擎健康状态")
        
        try:
            response = requests.get(f"{self.python_engine_url}/docs", timeout=5)
            if response.status_code == 200:
                self.print_success("Python AI 引擎运行正常")
                return True
            else:
                self.print_error(f"Python AI 引擎响应异常: {response.status_code}")
                return False
        except Exception as e:
            self.print_error(f"Python AI 引擎连接失败: {str(e)}")
            return False
            
    def generate_sse_token(self, project_id: int) -> Optional[str]:
        """生成 SSE Token"""
        self.print_step("Step 1", "生成 SSE Token")
        self.project_id = project_id
        
        url = f"{self.java_backend_url}/api/v1/projects/{project_id}/generate-token"
        
        try:
            response = requests.post(url, timeout=10)
            response.raise_for_status()
            
            data = response.json()
            if data.get("code") == 200:
                self.token = data["data"]["token"]
                sse_url = data["data"]["pythonSseUrl"]
                expire_seconds = data["data"]["expireSeconds"]
                
                self.print_success("Token 生成成功")
                self.print_info(f"Token: {self.token[:8]}...")
                self.print_info(f"SSE URL: {sse_url}")
                self.print_info(f"过期时间: {expire_seconds} 秒")
                
                return self.token
            else:
                self.print_error(f"Token 生成失败: {data.get('message')}")
                return None
                
        except Exception as e:
            self.print_error(f"Token 生成请求失败: {str(e)}")
            return None
            
    def verify_redis_token(self) -> bool:
        """验证 Redis Token"""
        self.print_step("Step 2", "验证 Redis Token")
        
        if not self.token:
            self.print_error("Token 未生成，请先生成 Token")
            return False
            
        try:
            import redis
            
            r = redis.Redis(
                host=self.redis_host,
                port=self.redis_port,
                password=self.redis_password,
                decode_responses=True
            )
            
            redis_key = f"sse:token:{self.token}"
            token_data = r.get(redis_key)
            
            if token_data:
                payload = json.loads(token_data)
                self.print_success("Redis Token 存在")
                self.print_info(f"项目 ID: {payload.get('projectId')}")
                self.print_info(f"源码路径: {payload.get('sourcePath')}")
                self.print_info(f"输出路径: {payload.get('outputPath')}")
                return True
            else:
                self.print_error("Redis Token 不存在或已过期")
                return False
                
        except ImportError:
            self.print_error("Redis 库未安装，请运行: pip install redis")
            return False
        except Exception as e:
            self.print_error(f"Redis 查询失败: {str(e)}")
            return False
            
    def test_sse_stream(self) -> bool:
        """测试 SSE 流式接口"""
        self.print_step("Step 3", "测试 SSE 流式接口")
        
        if not self.token:
            self.print_error("Token 未生成，请先生成 Token")
            return False
            
        sse_url = f"{self.python_engine_url}/api/v1/ai/stream-parse?token={self.token}"
        
        self.print_info(f"SSE URL: {sse_url}")
        print("\n开始接收事件流:")
        print("-" * 60)
        
        try:
            with requests.get(sse_url, stream=True, timeout=300) as response:
                response.raise_for_status()
                
                event_type = None
                event_data = []
                
                for line in response.iter_lines(decode_unicode=True):
                    if line:
                        print(line)
                        
                        if line.startswith("event:"):
                            event_type = line[6:].strip()
                        elif line.startswith("data:"):
                            event_data.append(line[5:].strip())
                        elif line == "" and event_type:
                            if event_type == "done":
                                print("-" * 60)
                                self.print_success("SSE 流式接口测试完成")
                                
                                try:
                                    result = json.loads(event_data[0])
                                    self.print_info(f"文件路径: {result.get('filePath')}")
                                    self.print_info(f"文件大小: {result.get('fileSize')} bytes")
                                    return True
                                except:
                                    return True
                                    
                            event_type = None
                            event_data = []
                            
                return True
                
        except Exception as e:
            self.print_error(f"SSE 连接失败: {str(e)}")
            return False
            
    def verify_document_generation(self) -> bool:
        """验证文档生成"""
        self.print_step("Step 4", "验证文档生成")
        
        if not self.project_id:
            self.print_error("项目 ID 未设置")
            return False
            
        time.sleep(2)
        
        markdown_path = f"./storage/projects/{self.project_id}/parsed/tutorial.md"
        
        if os.path.exists(markdown_path):
            file_size = os.path.getsize(markdown_path) / 1024
            
            self.print_success("文档生成成功")
            self.print_info(f"文件路径: {markdown_path}")
            self.print_info(f"文件大小: {file_size:.2f} KB")
            
            print("\n文档预览（前 20 行）:")
            print("-" * 60)
            with open(markdown_path, 'r', encoding='utf-8') as f:
                for i, line in enumerate(f):
                    if i >= 20:
                        break
                    print(f"   {line.rstrip()}")
            print("-" * 60)
            
            return True
        else:
            self.print_error("文档未生成")
            return False
            
    def run_full_test(self, project_id: int) -> bool:
        """运行完整测试"""
        print("\n" + "="*60)
        print("SSE 流式接口完整测试")
        print("="*60)
        
        results = []
        
        results.append(("Java 后端健康检查", self.test_java_backend_health()))
        results.append(("Python AI 引擎健康检查", self.test_python_engine_health()))
        
        if not all([r[1] for r in results]):
            self.print_error("服务健康检查失败，请先启动相关服务")
            return False
            
        results.append(("生成 SSE Token", self.generate_sse_token(project_id) is not None))
        results.append(("验证 Redis Token", self.verify_redis_token()))
        results.append(("测试 SSE 流式接口", self.test_sse_stream()))
        results.append(("验证文档生成", self.verify_document_generation()))
        
        print("\n" + "="*60)
        print("测试结果汇总")
        print("="*60)
        
        for test_name, result in results:
            status = "✅ 通过" if result else "❌ 失败"
            print(f"{test_name}: {status}")
            
        all_passed = all([r[1] for r in results])
        
        print("\n" + "="*60)
        if all_passed:
            print("🎉 所有测试通过！")
        else:
            print("⚠️  部分测试失败，请检查日志")
        print("="*60)
        
        return all_passed


def main():
    """主函数"""
    if len(sys.argv) < 2:
        print("使用方法: python test_sse_flow.py <project_id>")
        print("示例: python test_sse_flow.py 19")
        sys.exit(1)
        
    try:
        project_id = int(sys.argv[1])
    except ValueError:
        print("错误: project_id 必须是整数")
        sys.exit(1)
        
    tester = SSEFlowTester()
    success = tester.run_full_test(project_id)
    
    sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()
