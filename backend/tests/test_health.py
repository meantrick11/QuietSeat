import asyncio

import httpx

from app.main import app


def test_health_without_database():
    async def request():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1") as client:
            return await client.get("/api/health")

    response = asyncio.run(request())
    assert response.status_code == 200
    assert response.json() == {"service": "quietseat", "status": "ok"}
