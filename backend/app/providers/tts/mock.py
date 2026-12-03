"""Mock 语音合成：返回 0.4 秒静音 WAV。

不做"假 mp3"——返回真实可播放的 WAV，前端联调时能验证 <audio> 播放链路，
又不会误以为听到了真人声。
"""

from __future__ import annotations

import io
import wave

from app.providers.tts.base import Speech

_SAMPLE_RATE = 8000
_SECONDS = 0.4


def _silence_wav() -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(_SAMPLE_RATE)
        wav.writeframes(b"\x00\x00" * int(_SAMPLE_RATE * _SECONDS))
    return buffer.getvalue()


class MockTTSProvider:
    name = "mock"

    def synthesize(self, text: str) -> Speech:
        return Speech(audio=_silence_wav(), media_type="audio/wav", provider=self.name)
