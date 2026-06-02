"""
SSE 流式接口快速测试脚本
跳过 Redis Token 验证，直接测试 SSE 流式接口
"""

import sys
import io

# 设置标准输出为 UTF-8
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')

import requests
import json
import time
from typing import Optional


def quick_test_sse(project_id: int):
    """快速测试 SSE 流式接口"""

    print(f"\n{'='*60}")
    print(f"SSE Streaming Test - Project ID: {project_id}")
    print(f"{'='*60}\n")

    # Step 1: 生成 SSE Token
    print("[Step 1] Generate SSE Token...")

    token_url = f"http://localhost:8080/api/v1/projects/{project_id}/generate-token"

    try:
        response = requests.post(token_url, timeout=10)
        response.raise_for_status()

        data = response.json()

        if data.get("code") == 200:
            token = data["data"]["token"]
            sse_url = data["data"]["pythonSseUrl"]

            print(f"[OK] Token generated successfully")
            print(f"   Token: {token[:8]}...")
            print(f"   SSE URL: {sse_url}\n")

        else:
            print(f"[FAIL] Token generation failed: {data.get('message')}")
            return False

    except Exception as e:
        print(f"[FAIL] Token request failed: {str(e)}")
        return False

    # Step 2: 立即测试 SSE 流式接口（不验证 Redis）
    print("[Step 2] Test SSE streaming interface...")

    sse_url_with_token = f"{sse_url}?token={token}"

    print(f"SSE URL: {sse_url_with_token}")
    print(f"\nReceiving event stream:")
    print("-" * 60)

    try:
        start_time = time.time()

        with requests.get(sse_url_with_token, stream=True, timeout=300) as response:

            if response.status_code != 200:
                print(f"[FAIL] SSE connection failed: HTTP {response.status_code}")
                print(f"   Response: {response.text}")
                return False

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

                                print(f"\n[OK] SSE streaming test completed")
                                print(f"\nStatistics:")
                                print(f"   Total events: {event_count}")
                                print(f"   Total time: {elapsed_time:.2f} seconds")
                                print(f"\nFinal result:")
                                print(f"   Project ID: {final_result.get('projectId')}")
                                print(f"   File path: {final_result.get('filePath')}")
                                print(f"   File size: {final_result.get('fileSize')} bytes")
                                print(f"   Message: {final_result.get('message')}")

                                return True

                            except json.JSONDecodeError:
                                print("[WARN] Cannot parse final result")
                                return True

                        elif event_type == "error":
                            print("-" * 60)
                            print(f"\n[FAIL] SSE streaming error")

                            try:
                                error_data = json.loads(event_data[0])
                                print(f"   Error message: {error_data.get('message')}")
                            except:
                                print(f"   Error message: {event_data[0]}")

                            return False

                        event_type = None
                        event_data = []

            print("-" * 60)
            print(f"\n[WARN] SSE stream ended without done event")
            return False

    except requests.exceptions.Timeout:
        print("-" * 60)
        print(f"\n[FAIL] SSE connection timeout")
        return False
    except requests.exceptions.RequestException as e:
        print("-" * 60)
        print(f"\n[FAIL] SSE connection failed: {str(e)}")
        return False
    except Exception as e:
        print("-" * 60)
        print(f"\n[FAIL] Unknown error: {str(e)}")
        return False


def main():
    """主函数"""
    if len(sys.argv) < 2:
        print("Usage: python test_sse_quick.py <project_id>")
        print("Example: python test_sse_quick.py 19")
        sys.exit(1)

    try:
        project_id = int(sys.argv[1])
    except ValueError:
        print("Error: project_id must be an integer")
        sys.exit(1)

    success = quick_test_sse(project_id)

    sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()
