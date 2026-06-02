"""
SSE 流式接口测试脚本
测试 Python AI 引擎的 SSE 流式文档生成功能
"""

import requests
import json
import sys
import time
from typing import Optional


class SSEStreamTester:
    """SSE 流式接口测试器"""
    
    def __init__(self, python_engine_url: str = "http://localhost:8000"):
        self.python_engine_url = python_engine_url
        
    def test_sse_stream(self, token: str, timeout: int = 300) -> bool:
        """测试 SSE 流式接口"""
        print(f"\n{'='*60}")
        print(f"测试 SSE 流式接口")
        print(f"{'='*60}\n")
        
        sse_url = f"{self.python_engine_url}/api/v1/ai/stream-parse?token={token}"
        
        print(f"SSE URL: {sse_url}")
        print(f"超时时间: {timeout} 秒")
        
        print(f"\n开始接收事件流:")
        print("-" * 60)
        
        try:
            start_time = time.time()
            
            with requests.get(sse_url, stream=True, timeout=timeout) as response:
                response.raise_for_status()
                
                event_count = 0
                event_type = None
                event_data = []
                final_result = None
                
                for line in response.iter_lines(decode_unicode=True):
                    if line:
                        print(line)
                        
                        if line.startswith("event:"):
                            event_type = line[6:].strip()
                            event_count += 1
                        elif line.startswith("data:"):
                            event_data.append(line[5:].strip())
                        elif line == "" and event_type:
                            if event_type == "done":
                                print("-" * 60)
                                
                                try:
                                    final_result = json.loads(event_data[0])
                                    
                                    elapsed_time = time.time() - start_time
                                    
                                    print(f"\n✅ SSE 流式接口测试完成")
                                    print(f"\n统计信息:")
                                    print(f"   总事件数: {event_count}")
                                    print(f"   总耗时: {elapsed_time:.2f} 秒")
                                    print(f"\n最终结果:")
                                    print(f"   项目 ID: {final_result.get('projectId')}")
                                    print(f"   文件路径: {final_result.get('filePath')}")
                                    print(f"   文件大小: {final_result.get('fileSize')} bytes")
                                    print(f"   消息: {final_result.get('message')}")
                                    
                                    return True
                                    
                                except json.JSONDecodeError:
                                    print("⚠️  无法解析最终结果")
                                    return True
                                    
                            elif event_type == "error":
                                print("-" * 60)
                                print(f"\n❌ SSE 流式接口错误")
                                
                                try:
                                    error_data = json.loads(event_data[0])
                                    print(f"   错误信息: {error_data.get('message')}")
                                except:
                                    print(f"   错误信息: {event_data[0]}")
                                    
                                return False
                                
                            event_type = None
                            event_data = []
                            
                print("-" * 60)
                print(f"\n⚠️  SSE 流结束但未收到 done 事件")
                return False
                
        except requests.exceptions.Timeout:
            print("-" * 60)
            print(f"\n❌ SSE 连接超时（{timeout} 秒）")
            return False
        except requests.exceptions.RequestException as e:
            print("-" * 60)
            print(f"\n❌ SSE 连接失败: {str(e)}")
            return False
        except Exception as e:
            print("-" * 60)
            print(f"\n❌ 未知错误: {str(e)}")
            return False
            
    def test_sse_with_retry(self, token: str, max_retries: int = 3, retry_delay: int = 5) -> bool:
        """测试 SSE 流式接口（带重试）"""
        print(f"\n{'='*60}")
        print(f"测试 SSE 流式接口（带重试）")
        print(f"{'='*60}\n")
        
        print(f"最大重试次数: {max_retries}")
        print(f"重试延迟: {retry_delay} 秒")
        
        for attempt in range(1, max_retries + 1):
            print(f"\n第 {attempt}/{max_retries} 次尝试:")
            
            success = self.test_sse_stream(token)
            
            if success:
                return True
                
            if attempt < max_retries:
                print(f"\n等待 {retry_delay} 秒后重试...")
                time.sleep(retry_delay)
                
        print(f"\n❌ 所有尝试均失败")
        return False


def main():
    """主函数"""
    if len(sys.argv) < 2:
        print("使用方法:")
        print("  python test_sse_stream.py <token>")
        print("  python test_sse_stream.py <token> <timeout>")
        print("\n示例:")
        print("  python test_sse_stream.py a1b2c3d4e5f6...")
        print("  python test_sse_stream.py a1b2c3d4e5f6... 600")
        sys.exit(1)
        
    token = sys.argv[1]
    
    timeout = 300
    if len(sys.argv) >= 3:
        try:
            timeout = int(sys.argv[2])
        except ValueError:
            print("错误: timeout 必须是整数")
            sys.exit(1)
            
    tester = SSEStreamTester()
    success = tester.test_sse_stream(token, timeout)
    
    sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()
