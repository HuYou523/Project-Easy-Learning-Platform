"""
Redis Token 验证测试脚本
测试 Redis 中的 Token 存储和验证功能
"""

import redis
import json
import sys
from typing import Optional, Dict, Any


class RedisTokenTester:
    """Redis Token 测试器"""
    
    def __init__(self, host: str = "localhost", port: int = 6379, password: str = "123456", db: int = 0):
        self.host = host
        self.port = port
        self.password = password
        self.db = db
        self.redis_client = None
        
    def connect(self) -> bool:
        """连接 Redis"""
        print(f"\n{'='*60}")
        print("连接 Redis")
        print(f"{'='*60}\n")
        
        print(f"Redis 配置:")
        print(f"   主机: {self.host}")
        print(f"   端口: {self.port}")
        print(f"   数据库: {self.db}")
        
        try:
            self.redis_client = redis.Redis(
                host=self.host,
                port=self.port,
                password=self.password,
                db=self.db,
                decode_responses=True
            )
            
            result = self.redis_client.ping()
            
            if result:
                print(f"\n✅ Redis 连接成功")
                return True
            else:
                print(f"\n❌ Redis 连接失败")
                return False
                
        except redis.AuthenticationError:
            print(f"\n❌ Redis 认证失败，请检查密码")
            return False
        except redis.ConnectionError as e:
            print(f"\n❌ Redis 连接失败: {str(e)}")
            return False
        except Exception as e:
            print(f"\n❌ 未知错误: {str(e)}")
            return False
            
    def verify_token(self, token: str) -> Optional[Dict[str, Any]]:
        """验证 Token"""
        print(f"\n{'='*60}")
        print(f"验证 Redis Token")
        print(f"{'='*60}\n")
        
        if not self.redis_client:
            print("❌ Redis 未连接，请先调用 connect()")
            return None
            
        redis_key = f"sse:token:{token}"
        
        print(f"查询 Key: {redis_key}")
        
        try:
            token_data = self.redis_client.get(redis_key)
            
            if token_data:
                payload = json.loads(token_data)
                
                print(f"\n✅ Token 存在")
                print(f"\nToken 载荷:")
                print(json.dumps(payload, indent=2, ensure_ascii=False))
                
                print(f"\n详细信息:")
                print(f"   项目 ID: {payload.get('projectId')}")
                print(f"   源码路径: {payload.get('sourcePath')}")
                print(f"   输出路径: {payload.get('outputPath')}")
                
                return payload
            else:
                print(f"\n❌ Token 不存在或已过期")
                return None
                
        except json.JSONDecodeError as e:
            print(f"\n❌ Token 数据格式错误: {str(e)}")
            return None
        except Exception as e:
            print(f"\n❌ 查询失败: {str(e)}")
            return None
            
    def check_token_ttl(self, token: str) -> Optional[int]:
        """检查 Token 过期时间"""
        print(f"\n{'='*60}")
        print(f"检查 Token 过期时间")
        print(f"{'='*60}\n")
        
        if not self.redis_client:
            print("❌ Redis 未连接，请先调用 connect()")
            return None
            
        redis_key = f"sse:token:{token}"
        
        try:
            ttl = self.redis_client.ttl(redis_key)
            
            if ttl > 0:
                print(f"✅ Token 剩余有效时间: {ttl} 秒")
                return ttl
            elif ttl == -1:
                print(f"⚠️  Token 永不过期")
                return -1
            else:
                print(f"❌ Token 不存在或已过期")
                return None
                
        except Exception as e:
            print(f"❌ 查询失败: {str(e)}")
            return None
            
    def delete_token(self, token: str) -> bool:
        """删除 Token"""
        print(f"\n{'='*60}")
        print(f"删除 Token")
        print(f"{'='*60}\n")
        
        if not self.redis_client:
            print("❌ Redis 未连接，请先调用 connect()")
            return False
            
        redis_key = f"sse:token:{token}"
        
        try:
            result = self.redis_client.delete(redis_key)
            
            if result > 0:
                print(f"✅ Token 已删除")
                return True
            else:
                print(f"⚠️  Token 不存在或已被删除")
                return False
                
        except Exception as e:
            print(f"❌ 删除失败: {str(e)}")
            return False
            
    def list_all_tokens(self) -> list:
        """列出所有 SSE Token"""
        print(f"\n{'='*60}")
        print(f"列出所有 SSE Token")
        print(f"{'='*60}\n")
        
        if not self.redis_client:
            print("❌ Redis 未连接，请先调用 connect()")
            return []
            
        try:
            keys = self.redis_client.keys("sse:token:*")
            
            if keys:
                print(f"找到 {len(keys)} 个 Token:\n")
                
                for i, key in enumerate(keys, 1):
                    token = key.replace("sse:token:", "")
                    ttl = self.redis_client.ttl(key)
                    
                    print(f"{i}. Token: {token[:8]}... (TTL: {ttl}秒)")
                    
                return keys
            else:
                print("未找到任何 Token")
                return []
                
        except Exception as e:
            print(f"❌ 查询失败: {str(e)}")
            return []
            
    def test_token_lifecycle(self, token: str):
        """测试 Token 生命周期"""
        print(f"\n{'='*60}")
        print(f"测试 Token 生命周期")
        print(f"{'='*60}\n")
        
        print("1. 验证 Token 存在:")
        payload = self.verify_token(token)
        
        if payload:
            print("\n2. 检查 Token TTL:")
            ttl = self.check_token_ttl(token)
            
            print("\n3. 删除 Token:")
            deleted = self.delete_token(token)
            
            print("\n4. 再次验证 Token:")
            self.verify_token(token)
            
            return deleted
            
        return False


def main():
    """主函数"""
    if len(sys.argv) < 2:
        print("使用方法:")
        print("  python test_redis_token.py verify <token>")
        print("  python test_redis_token.py ttl <token>")
        print("  python test_redis_token.py delete <token>")
        print("  python test_redis_token.py list")
        print("  python test_redis_token.py lifecycle <token>")
        print("\n示例:")
        print("  python test_redis_token.py verify a1b2c3d4e5f6...")
        print("  python test_redis_token.py list")
        sys.exit(1)
        
    command = sys.argv[1].lower()
    
    tester = RedisTokenTester()
    
    if not tester.connect():
        sys.exit(1)
        
    if command == "verify":
        if len(sys.argv) < 3:
            print("错误: 请提供 token")
            sys.exit(1)
            
        token = sys.argv[2]
        payload = tester.verify_token(token)
        sys.exit(0 if payload else 1)
        
    elif command == "ttl":
        if len(sys.argv) < 3:
            print("错误: 请提供 token")
            sys.exit(1)
            
        token = sys.argv[2]
        ttl = tester.check_token_ttl(token)
        sys.exit(0 if ttl is not None else 1)
        
    elif command == "delete":
        if len(sys.argv) < 3:
            print("错误: 请提供 token")
            sys.exit(1)
            
        token = sys.argv[2]
        deleted = tester.delete_token(token)
        sys.exit(0 if deleted else 1)
        
    elif command == "list":
        keys = tester.list_all_tokens()
        sys.exit(0)
        
    elif command == "lifecycle":
        if len(sys.argv) < 3:
            print("错误: 请提供 token")
            sys.exit(1)
            
        token = sys.argv[2]
        success = tester.test_token_lifecycle(token)
        sys.exit(0 if success else 1)
        
    else:
        print(f"错误: 未知命令 '{command}'")
        sys.exit(1)


if __name__ == "__main__":
    main()
