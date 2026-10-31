import sys
import asyncio

def create_selector_loop():
    return asyncio.SelectorEventLoop()

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

import uvicorn

if __name__ == "__main__":
    config = uvicorn.Config(
        "app.main:app",
        host="127.0.0.1",
        port=8000,
        loop="run_server:create_selector_loop",
        log_level="info"
    )
    server = uvicorn.Server(config)
    server.run()
