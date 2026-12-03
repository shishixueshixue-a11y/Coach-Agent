"""对话历史的存储与查询测试。"""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.api.deps import get_current_coach_id, get_db
from app.main import app
from app.services import conversation_service as svc


def test_conversation_flow(db, coach) -> None:
    conversation = svc.create_conversation(db, coach.id)
    svc.append_message(db, conversation, "user", "帮我查一下学员")
    svc.append_message(db, conversation, "assistant", "好的，这是你的学员：…")

    assert conversation.title == "帮我查一下学员"
    assert conversation.message_count == 2

    rows = svc.list_conversations(db, coach.id)
    assert rows[0].id == conversation.id

    history = svc.history_for_seed(db, conversation)
    assert history == [("user", "帮我查一下学员"), ("assistant", "好的，这是你的学员：…")]


def test_history_skips_pending_placeholder(db, coach) -> None:
    conversation = svc.create_conversation(db, coach.id)
    svc.append_message(db, conversation, "user", "给王芳建一节课")
    svc.append_message(db, conversation, "assistant", "（等待确认：create_lesson）")

    history = svc.history_for_seed(db, conversation)
    assert history == [("user", "给王芳建一节课")], "占位消息不该回灌给模型"


def test_title_keeps_first_user_message(db, coach) -> None:
    conversation = svc.create_conversation(db, coach.id)
    svc.append_message(db, conversation, "user", "我明天有几节课")
    svc.append_message(db, conversation, "user", "后天呢")

    assert conversation.title == "我明天有几节课"


def test_delete_conversation(db, coach) -> None:
    conversation = svc.create_conversation(db, coach.id)
    svc.append_message(db, conversation, "user", "你好")
    conversation_id = conversation.id

    svc.delete_conversation(db, coach.id, conversation_id)
    rows = svc.list_conversations(db, coach.id)
    assert all(item.id != conversation_id for item in rows)


def test_api_list_and_detail(db, coach) -> None:
    conversation = svc.create_conversation(db, coach.id)
    svc.append_message(db, conversation, "user", "我明天有几节课")

    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_coach_id] = lambda: coach.id
    try:
        client = TestClient(app)
        listed = client.get("/api/conversations")
        assert listed.status_code == 200, listed.text
        assert any(item["id"] == conversation.id for item in listed.json())

        detail = client.get(f"/api/conversations/{conversation.id}")
        assert detail.status_code == 200
        body = detail.json()
        assert body["messages"][0]["content"] == "我明天有几节课"
        assert body["messages"][0]["created_at"]
    finally:
        app.dependency_overrides.clear()
