"""
OpenAI API 连接测试脚本
用于诊断 API 连接问题
"""

import os
import sys
import io

# 设置标准输出为 UTF-8
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')

# 设置环境变量
os.environ.setdefault("OPENAI_API_KEY", "sk-05cda347c0324ef9a6c7e655dc7e17e5")
os.environ.setdefault("OPENAI_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1")

def test_openai_api():
    """测试 OpenAI API 连接"""
    
    print("=" * 60)
    print("OpenAI API Connection Test")
    print("=" * 60)
    
    # 读取配置
    api_key = os.getenv("OPENAI_API_KEY", "sk-05cda347c0324ef9a6c7e655dc7e17e5")
    base_url = os.getenv("OPENAI_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1")
    
    print(f"\nAPI Key: {api_key[:8]}...")
    print(f"Base URL: {base_url}")
    
    # 测试不同的模型名称
    models_to_test = [
        "qwen3-max",
        "qwen-max",
        "qwen-plus",
        "qwen-turbo",
        "deepseek-chat"
    ]
    
    try:
        from openai import OpenAI
        
        print(f"\nInitializing OpenAI client...")
        
        client = OpenAI(
            api_key=api_key,
            base_url=base_url,
            timeout=30.0
        )
        
        print(f"[OK] OpenAI client initialized successfully\n")
        
        for model in models_to_test:
            print(f"\n{'='*40}")
            print(f"Testing model: {model}")
            print(f"{'='*40}")
            
            try:
                response = client.chat.completions.create(
                    model=model,
                    messages=[
                        {"role": "user", "content": "Hello, please introduce yourself in one sentence"}
                    ],
                    max_tokens=50,
                    timeout=10.0
                )
                
                content = response.choices[0].message.content
                usage = response.usage
                
                print(f"[OK] Model {model} called successfully!")
                print(f"   Response: {content[:100]}...")
                print(f"   Token usage: input={usage.prompt_tokens}, output={usage.completion_tokens}")
                
                return True
                
            except Exception as e:
                error_type = type(e).__name__
                error_msg = str(e)
                
                if "404" in error_msg:
                    print(f"[FAIL] Model {model} not found (404)")
                elif "401" in error_msg:
                    print(f"[FAIL] Authentication failed (401) - Check API Key")
                    return False
                elif "timeout" in error_msg.lower():
                    print(f"[WARN] Model {model} request timeout")
                else:
                    print(f"[FAIL] Model {model} call failed:")
                    print(f"   Error type: {error_type}")
                    print(f"   Error message: {error_msg}")
                    
        print(f"\n{'='*60}")
        print(f"All models tested")
        print(f"{'='*60}")
        
        return False
        
    except ImportError as e:
        print(f"[ERROR] Missing dependency: {str(e)}")
        print(f"Please run: pip install openai")
        return False
    except Exception as e:
        print(f"[ERROR] Initialization failed: {str(e)}")
        return False


if __name__ == "__main__":
    success = test_openai_api()
    sys.exit(0 if success else 1)
