"""图片场景二：纸质资料字段抽取（Mock 通道）。"""

from __future__ import annotations

import pytest

# ---------------- 图片场景二：纸质资料抽取 ----------------


def test_mock_vision_extracts_student_fields() -> None:
    from app.providers.vision.mock import MockVisionProvider

    draft = MockVisionProvider().extract_student(b"fake-image", filename="form.jpg")
    assert draft["name"] and draft["phone"]
    assert len(draft["phone"]) == 11


def test_mock_vision_rejects_empty_image() -> None:
    from app.providers.vision.base import VisionError
    from app.providers.vision.mock import MockVisionProvider

    with pytest.raises(VisionError):
        MockVisionProvider().extract_student(b"")
