"""
运行所有测试的主脚本
自动运行完整的测试流程
"""

import subprocess
import sys
import os
from typing import List, Tuple


class TestRunner:
    """测试运行器"""
    
    def __init__(self, project_id: int):
        self.project_id = project_id
        self.test_results: List[Tuple[str, bool]] = []
        
    def print_header(self, title: str):
        """打印标题"""
        print("\n" + "="*60)
        print(title)
        print("="*60)
        
    def print_step(self, step: str):
        """打印步骤"""
        print(f"\n>>> {step}")
        
    def run_command(self, command: List[str]) -> Tuple[bool, str]:
        """运行命令"""
        try:
            result = subprocess.run(
                command,
                capture_output=True,
                text=True,
                timeout=600
            )
            
            success = result.returncode == 0
            output = result.stdout + result.stderr
            
            return success, output
            
        except subprocess.TimeoutExpired:
            return False, "命令超时"
        except Exception as e:
            return False, str(e)
            
    def test_java_backend_health(self) -> bool:
        """测试 Java 后端健康状态"""
        self.print_step("测试 Java 后端健康状态")
        
        try:
            import requests
            response = requests.get("http://localhost:8080/api/v1/test/db-connection", timeout=5)
            success = response.status_code == 200
            
            if success:
                print("✅ Java 后端运行正常")
            else:
                print(f"❌ Java 后端响应异常: {response.status_code}")
                
            return success
            
        except Exception as e:
            print(f"❌ Java 后端连接失败: {str(e)}")
            return False
            
    def test_python_engine_health(self) -> bool:
        """测试 Python AI 引擎健康状态"""
        self.print_step("测试 Python AI 引擎健康状态")
        
        try:
            import requests
            response = requests.get("http://localhost:8000/docs", timeout=5)
            success = response.status_code == 200
            
            if success:
                print("✅ Python AI 引擎运行正常")
            else:
                print(f"❌ Python AI 引擎响应异常: {response.status_code}")
                
            return success
            
        except Exception as e:
            print(f"❌ Python AI 引擎连接失败: {str(e)}")
            return False
            
    def test_redis_health(self) -> bool:
        """测试 Redis 健康状态"""
        self.print_step("测试 Redis 健康状态")
        
        try:
            import redis
            r = redis.Redis(host="localhost", port=6379, password="123456", decode_responses=True)
            result = r.ping()
            
            if result:
                print("✅ Redis 运行正常")
                return True
            else:
                print("❌ Redis 响应异常")
                return False
                
        except Exception as e:
            print(f"❌ Redis 连接失败: {str(e)}")
            return False
            
    def run_all_tests(self) -> bool:
        """运行所有测试"""
        self.print_header(f"运行所有测试 - 项目 ID: {self.project_id}")
        
        print("\n前置检查:")
        print("-" * 60)
        
        java_ok = self.test_java_backend_health()
        python_ok = self.test_python_engine_health()
        redis_ok = self.test_redis_health()
        
        if not all([java_ok, python_ok, redis_ok]):
            print("\n❌ 前置检查失败，请先启动相关服务")
            return False
            
        print("\n✅ 所有服务运行正常")
        
        self.test_results.append(("Java 后端健康检查", java_ok))
        self.test_results.append(("Python AI 引擎健康检查", python_ok))
        self.test_results.append(("Redis 健康检查", redis_ok))
        
        print("\n" + "="*60)
        print("开始运行测试")
        print("="*60)
        
        success, output = self.run_command([
            sys.executable,
            "test_sse_flow.py",
            str(self.project_id)
        ])
        
        self.test_results.append(("完整 SSE 流程测试", success))
        
        if success:
            print("\n✅ 完整 SSE 流程测试通过")
        else:
            print(f"\n❌ 完整 SSE 流程测试失败")
            print(f"\n输出:\n{output}")
            
        self.print_summary()
        
        return all([result for _, result in self.test_results])
        
    def print_summary(self):
        """打印测试结果汇总"""
        self.print_header("测试结果汇总")
        
        passed = sum(1 for _, result in self.test_results if result)
        total = len(self.test_results)
        
        print(f"\n总计: {passed}/{total} 测试通过\n")
        
        for test_name, result in self.test_results:
            status = "✅ 通过" if result else "❌ 失败"
            print(f"  {test_name}: {status}")
            
        print("\n" + "="*60)
        
        if passed == total:
            print("🎉 所有测试通过！")
        else:
            print("⚠️  部分测试失败，请检查日志")
            
        print("="*60)


def main():
    """主函数"""
    if len(sys.argv) < 2:
        print("使用方法: python run_all_tests.py <project_id>")
        print("示例: python run_all_tests.py 19")
        sys.exit(1)
        
    try:
        project_id = int(sys.argv[1])
    except ValueError:
        print("错误: project_id 必须是整数")
        sys.exit(1)
        
    runner = TestRunner(project_id)
    success = runner.run_all_tests()
    
    sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()
