"""
Token 生成测试脚本
测试 Java 后端的 SSE Token 生成功能
"""

import requests
import json
import sys
from typing import Optional, Dict, Any


class TokenGeneratorTester:
    """Token 生成测试器"""
    
    def __init__(self, java_backend_url: str = "http://localhost:8080"):
        self.java_backend_url = java_backend_url
        
    def generate_token(self, project_id: int) -> Optional[Dict[str, Any]]:
        """生成 SSE Token"""
        print(f"\n{'='*60}")
        print(f"生成 SSE Token - 项目 ID: {project_id}")
        print(f"{'='*60}\n")
        
        url = f"{self.java_backend_url}/api/v1/projects/{project_id}/generate-token"
        
        try:
            print(f"请求 URL: {url}")
            response = requests.post(url, timeout=10)
            
            print(f"响应状态码: {response.status_code}")
            print(f"响应头: {dict(response.headers)}")
            
            response.raise_for_status()
            
            data = response.json()
            print(f"\n响应内容:")
            print(json.dumps(data, indent=2, ensure_ascii=False))
            
            if data.get("code") == 200:
                token_data = data["data"]
                print(f"\n✅ Token 生成成功")
                print(f"   Token: {token_data['token'][:8]}...")
                print(f"   SSE URL: {token_data['pythonSseUrl']}")
                print(f"   过期时间: {token_data['expireSeconds']} 秒")
                
                return token_data
            else:
                print(f"\n❌ Token 生成失败: {data.get('message')}")
                return None
                
        except requests.exceptions.RequestException as e:
            print(f"\n❌ 请求失败: {str(e)}")
            return None
        except Exception as e:
            print(f"\n❌ 未知错误: {str(e)}")
            return None
            
    def test_multiple_tokens(self, project_id: int, count: int = 3):
        """测试多次生成 Token"""
        print(f"\n{'='*60}")
        print(f"测试多次生成 Token - 生成 {count} 次")
        print(f"{'='*60}\n")
        
        tokens = []
        
        for i in range(count):
            print(f"\n第 {i+1}/{count} 次生成:")
            token_data = self.generate_token(project_id)
            
            if token_data:
                tokens.append(token_data['token'])
                
            if i < count - 1:
                print("\n等待 1 秒...")
                import time
                time.sleep(1)
                
        print(f"\n{'='*60}")
        print(f"测试结果:")
        print(f"{'='*60}")
        print(f"成功生成: {len(tokens)}/{count} 个 Token")
        
        if len(tokens) > 0:
            print(f"\n生成的 Token 列表:")
            for i, token in enumerate(tokens, 1):
                print(f"  {i}. {token[:8]}...")
                
        return tokens


def main():
    """主函数"""
    if len(sys.argv) < 2:
        print("使用方法: python test_token_generation.py <project_id> [count]")
        print("示例:")
        print("  python test_token_generation.py 19")
        print("  python test_token_generation.py 19 5")
        sys.exit(1)
        
    try:
        project_id = int(sys.argv[1])
    except ValueError:
        print("错误: project_id 必须是整数")
        sys.exit(1)
        
    count = 1
    if len(sys.argv) >= 3:
        try:
            count = int(sys.argv[2])
        except ValueError:
            print("错误: count 必须是整数")
            sys.exit(1)
            
    tester = TokenGeneratorTester()
    
    if count == 1:
        token_data = tester.generate_token(project_id)
        sys.exit(0 if token_data else 1)
    else:
        tokens = tester.test_multiple_tokens(project_id, count)
        sys.exit(0 if len(tokens) == count else 1)


if __name__ == "__main__":
    main()
