"""
全链路集成测试脚本

模拟真实用户调用链路：
1. POST /api/v1/projects/analyze  提交分析任务
2. GET  /api/v1/projects/tasks/{task_id}  轮询任务状态
3. GET  /api/v1/projects/{task_id}/docs  获取生成结果

使用方法：
    # 确保服务已启动
    python -m uvicorn app.main:app --host 0.0.0.0 --port 8000

    # 运行测试
    python tests/scripts/test_api_pipeline.py
"""
import asyncio
import sys
import time

import httpx

BASE_URL = "http://localhost:8000/api/v1"
TEST_PROJECT_PATH = r"G:\Ai_Project\projectStudyHelper\backend\easy_study_demo\storage\projects\19"
POLL_INTERVAL = 5
MAX_POLL_TIME = 600


async def wait_for_server(timeout: int = 30) -> bool:
    print(f"等待服务启动: {BASE_URL}")
    start = time.time()
    async with httpx.AsyncClient() as client:
        while time.time() - start < timeout:
            try:
                resp = await client.get("http://localhost:8000/health", timeout=5.0)
                if resp.status_code == 200:
                    print("服务已就绪\n")
                    return True
            except httpx.ConnectError:
                pass
            await asyncio.sleep(1)
    print(f"服务未在 {timeout} 秒内启动")
    return False


async def main():
    if not await wait_for_server():
        sys.exit(1)

    async with httpx.AsyncClient() as client:
        # Step 1: 提交分析任务
        print("=" * 60)
        print("Step 1: 提交分析任务")
        print("=" * 60)

        resp = await client.post(
            f"{BASE_URL}/projects/analyze",
            json={"project_path": TEST_PROJECT_PATH},
            timeout=30.0,
        )

        if resp.status_code != 200:
            print(f"提交任务失败: HTTP {resp.status_code}, {resp.text}")
            sys.exit(1)

        data = resp.json()
        task_id = data["task_id"]
        status = data["status"]
        print(f"任务已提交: task_id={task_id}, status={status}\n")

        # Step 2: 轮询任务状态
        print("=" * 60)
        print("Step 2: 轮询任务状态")
        print("=" * 60)

        start = time.time()
        while time.time() - start < MAX_POLL_TIME:
            resp = await client.get(f"{BASE_URL}/projects/tasks/{task_id}", timeout=10.0)

            if resp.status_code != 200:
                print(f"查询状态失败: HTTP {resp.status_code}")
                sys.exit(1)

            result = resp.json()
            current_status = result["status"]
            progress = result["progress"]
            message = result["message"]

            print(f"  [{current_status}] {progress}% - {message}")

            if current_status in ("COMPLETED", "FAILED"):
                break

            await asyncio.sleep(POLL_INTERVAL)

        if current_status == "FAILED":
            print(f"\n任务执行失败: {message}")
            sys.exit(1)

        print(f"\n任务完成: {message}\n")

        # Step 3: 获取文档结果
        print("=" * 60)
        print("Step 3: 获取文档结果")
        print("=" * 60)

        resp = await client.get(f"{BASE_URL}/projects/{task_id}/docs", timeout=10.0)

        if resp.status_code != 200:
            print(f"获取文档失败: HTTP {resp.status_code}, {resp.text}")
            sys.exit(1)

        doc_result = resp.json()
        output_dir = doc_result["output_dir"]
        files = doc_result["files"]

        print(f"输出目录: {output_dir}")
        print(f"生成文件数: {len(files)}")
        print()

        for f in files:
            content_len = len(f["content"])
            print(f"  {f['relative_path']} ({content_len} 字符)")

        print()
        print("测试通过！")


if __name__ == "__main__":
    asyncio.run(main())
