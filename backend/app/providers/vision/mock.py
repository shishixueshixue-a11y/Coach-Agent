"""Mock 视觉：返回固定地址。

为什么要它：图片入口的**链路**（上传 → 识别 → geocode → 建档）必须先能跑通，
而模型本身是可以替换的。演示时用 Mock 能保证"换个网络/额度用完"也不会翻车。
"""

from __future__ import annotations

from app.providers.vision.base import VisionError

DEFAULT_ADDRESS = "北京市海淀区中关村大街27号"


class MockVisionProvider:
    name = "mock"

    def __init__(self, address: str = DEFAULT_ADDRESS) -> None:
        self.address = address

    def extract_address(self, image_bytes: bytes, *, filename: str = "") -> str:
        if not image_bytes:
            raise VisionError("图片为空")
        return self.address

    def extract_student(self, image_bytes: bytes, *, filename: str = "") -> dict:
        if not image_bytes:
            raise VisionError("图片为空")
        return {
            "name": "张三",
            "phone": "13800138000",
            "address": self.address,
            "note": "Mock 识别结果，仅用于跑通链路",
        }
