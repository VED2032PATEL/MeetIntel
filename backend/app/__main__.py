import uvicorn

from app.core.config import Settings

if __name__ == "__main__":
    settings = Settings()
    uvicorn.run("app.main:app", host=settings.host, port=settings.port, access_log=False,
                ws_max_size=8192, ws_max_queue=32)
