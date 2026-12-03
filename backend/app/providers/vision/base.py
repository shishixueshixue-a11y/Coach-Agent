"""视觉 Provider：从图片里抽文本（P0 用来识别地址截图）。

手册对图片的要求是"入口必做，模型可 Mock"。所以这里把接口固定下来：
`extract_address(image_bytes) -> str`，谁实现都行。
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable


class VisionError(RuntimeError):
    """视觉模型不可用或返回不可解析。"""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


@runtime_checkable
class VisionProvider(Protocol):
    name: str

    def extract_address(self, image_bytes: bytes, *, filename: str = "") -> str:
        """从图片中提取地址文本；提取不到就抛 VisionError。"""
        ...

    def extract_student(self, image_bytes: bytes, *, filename: str = "") -> dict:
        """从纸质资料（登记表/驾驶证/名片）里抽取学员字段。

        返回 {"name", "phone", "address", "note"}；读不到的字段是空字符串。
        模型抽错也不要在这里改数据——确认由教练在页面上做。
        """
        ...
