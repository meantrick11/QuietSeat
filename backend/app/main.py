from fastapi import FastAPI

app = FastAPI(title="静隅 QuietSeat", version="0.1.0")


@app.get("/api/health", tags=["系统"])
def health() -> dict[str, str]:
    """仅检查 API 进程，避免把进程存活误报为数据库可用。"""
    return {"service": "quietseat", "status": "ok"}
