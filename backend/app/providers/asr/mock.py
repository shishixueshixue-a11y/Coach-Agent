"""Mock 语音识别：永远返回固定文本。

作用有两个：断网/无 Key 时演示"语音→对话"链路；单元测试不碰网络。
"""

from __future__ import annotations

from app.providers.asr.base import Transcript

MOCK_TEXT = "帮我查一下明天有几节课"


class MockASRProvider:
    name = "mock"

    def transcribe(self, audio: bytes, filename: str) -> Transcript:
        return Transcript(text=MOCK_TEXT, provider=self.name)
