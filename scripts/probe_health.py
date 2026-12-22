"""仅用于 M0.4 已获准启动的本机 Vite 代理。"""

from http.client import HTTPConnection
import json


def validate_response(status, payload):
    if status != 200 or json.loads(payload) != {"service": "quietseat", "status": "ok"}:
        raise ValueError(f"健康检查响应不符合约定，HTTP {status}")


if __name__ == "__main__":
    connection = HTTPConnection("127.0.0.1", 5173, timeout=5)
    try:
        connection.request("GET", "/api/health")
        response = connection.getresponse()
        validate_response(response.status, response.read(8192))
        print("GET /api/health 200 · quietseat ok")
    finally:
        connection.close()
