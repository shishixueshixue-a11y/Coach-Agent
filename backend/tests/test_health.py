"""第一个测试：验证应用能装配、路由能响应。

这里刻意不连真实数据库，用 FastAPI 的 dependency_overrides 把 get_db 换成假对象。
这就是"单元测试不依赖外部服务"的最小示范，M3 之后所有 service 测试都沿用这个思路。
"""

from fastapi.testclient import TestClient

from app.api.deps import get_db
from app.main import app

client = TestClient(app)


class _FakeDB:
    def execute(self, *_args, **_kwargs):
        return None


def _override_db():
    yield _FakeDB()


def test_root():
    response = client.get("/")
    assert response.status_code == 200
    assert response.json()["name"] == "coach-agent"


def test_health_ok():
    app.dependency_overrides[get_db] = _override_db
    try:
        response = client.get("/api/health")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "db": "ok"}
