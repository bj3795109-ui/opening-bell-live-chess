"""Analysis worker entrypoint:  ENGINE_POOL_SIZE=4 python worker.py"""
import asyncio

from dotenv import load_dotenv

load_dotenv()

from services.analysis_server import serve  # noqa: E402

if __name__ == "__main__":
    asyncio.run(serve())
