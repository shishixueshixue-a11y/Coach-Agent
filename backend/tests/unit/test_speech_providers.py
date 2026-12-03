"""语音 Provider 单测：只测参数拼装与错误映射，绝不联网。

真实调用在 `scripts/smoke_speech.py` 里手动跑，测试只保证"发出去的东西是对的"。
"""

from __future__ import annotations

from types import SimpleNamespace

import httpx
import pytest

from app.providers.asr import get_asr_provider
from app.providers.asr.audio import normalize_audio
from app.providers.asr.base import ASRError
from app.providers.asr.mock import MOCK_TEXT, MockASRProvider
from app.providers.asr.siliconflow import SiliconFlowASR, guess_mime
from app.providers.tts import get_tts_provider, tts_mode
from app.providers.tts.base import TTSError
from app.providers.tts.mock import MockTTSProvider
from app.providers.tts.siliconflow import SiliconFlowTTS


class FakeResponse:
    def __init__(self, status_code=200, body=None, content=b"", headers=None, text=""):
        self.status_code = status_code
        self._body = body
        self.content = content
        self.headers = headers or {}
        self.text = text

    def json(self):
        if self._body is None:
            raise ValueError("not json")
        return self._body


class FakeClient:
    def __init__(self, response=None, error=None):
        self.response = response
        self.error = error
        self.calls: list[tuple[str, dict]] = []

    def post(self, url, **kwargs):
        self.calls.append((url, kwargs))
        if self.error is not None:
            raise self.error
        return self.response


# ---------- Mock ----------


def test_mock_asr_returns_fixed_text():
    result = MockASRProvider().transcribe(b"audio", "a.webm")
    assert result.text == MOCK_TEXT
    assert result.provider == "mock"


def test_mock_tts_returns_playable_wav():
    speech = MockTTSProvider().synthesize("你好")
    assert speech.media_type == "audio/wav"
    assert speech.audio[:4] == b"RIFF"
    assert len(speech.audio) > 1000


# ---------- 硅基流动 ASR ----------


def test_asr_posts_multipart_with_model_and_bearer():
    client = FakeClient(FakeResponse(body={"text": " 明天几节课 "}))
    provider = SiliconFlowASR(
        api_key="sk-test",
        base_url="https://api.siliconflow.cn/v1",
        model="FunAudioLLM/SenseVoiceSmall",
        client=client,
    )

    result = provider.transcribe(b"ID3-bytes", "clip.mp3")

    url, kwargs = client.calls[0]
    assert url == "https://api.siliconflow.cn/v1/audio/transcriptions"
    assert kwargs["headers"]["Authorization"] == "Bearer sk-test"
    assert kwargs["data"] == {"model": "FunAudioLLM/SenseVoiceSmall"}
    filename, payload, mime = kwargs["files"]["file"]
    assert (filename, payload, mime) == ("clip.mp3", b"ID3-bytes", "audio/mpeg")
    assert result.text == "明天几节课"


def test_asr_maps_401_to_non_retryable():
    client = FakeClient(FakeResponse(status_code=401))
    provider = SiliconFlowASR(api_key="sk-bad", client=client)

    with pytest.raises(ASRError) as exc:
        provider.transcribe(b"x", "a.mp3")

    assert "鉴权" in exc.value.message
    assert exc.value.retryable is False


def test_asr_maps_429_to_retryable():
    client = FakeClient(FakeResponse(status_code=429))
    provider = SiliconFlowASR(api_key="sk-test", client=client)

    with pytest.raises(ASRError) as exc:
        provider.transcribe(b"x", "a.mp3")

    assert exc.value.retryable is True


def test_asr_empty_text_is_retryable():
    client = FakeClient(FakeResponse(body={"text": "   "}))
    provider = SiliconFlowASR(api_key="sk-test", client=client)

    with pytest.raises(ASRError) as exc:
        provider.transcribe(b"x", "a.mp3")

    assert exc.value.retryable is True


def test_asr_transport_error_is_wrapped():
    client = FakeClient(error=httpx.ConnectTimeout("boom"))
    provider = SiliconFlowASR(api_key="sk-test", client=client)

    with pytest.raises(ASRError) as exc:
        provider.transcribe(b"x", "a.mp3")

    assert "请求失败" in exc.value.message


def test_asr_without_key_fails_fast():
    provider = SiliconFlowASR(api_key="", client=FakeClient(FakeResponse()))

    with pytest.raises(ASRError) as exc:
        provider.transcribe(b"x", "a.mp3")

    assert exc.value.retryable is False


# ---------- 硅基流动 TTS ----------


def test_tts_posts_json_and_returns_audio():
    client = FakeClient(FakeResponse(content=b"ID3-mp3", headers={"content-type": "audio/mpeg"}))
    provider = SiliconFlowTTS(
        api_key="sk-test",
        base_url="https://api.siliconflow.cn/v1",
        model="FunAudioLLM/CosyVoice2-0.5B",
        voice="FunAudioLLM/CosyVoice2-0.5B:anna",
        client=client,
    )

    speech = provider.synthesize(" 明天见 ")

    url, kwargs = client.calls[0]
    assert url == "https://api.siliconflow.cn/v1/audio/speech"
    assert kwargs["json"] == {
        "model": "FunAudioLLM/CosyVoice2-0.5B",
        "input": "明天见",
        "voice": "FunAudioLLM/CosyVoice2-0.5B:anna",
        "response_format": "mp3",
        "stream": False,
    }
    assert speech.audio == b"ID3-mp3"
    assert speech.media_type == "audio/mpeg"


def test_tts_maps_400_to_non_retryable():
    client = FakeClient(FakeResponse(status_code=400, text="voice not found"))
    provider = SiliconFlowTTS(api_key="sk-test", client=client)

    with pytest.raises(TTSError) as exc:
        provider.synthesize("你好")

    assert exc.value.retryable is False
    assert "400" in exc.value.message


# ---------- 工厂与格式 ----------


def test_guess_mime_covers_browser_recordings():
    assert guess_mime("a.webm") == "audio/webm"
    assert guess_mime("a.M4A") == "audio/mp4"
    assert guess_mime("a.unknownext") == "application/octet-stream"


def test_normalize_audio_passes_mp3_through():
    data, name = normalize_audio(b"ID3", "clip.mp3")
    assert (data, name) == (b"ID3", "clip.mp3")


def test_auto_provider_falls_back_to_mock_without_key(monkeypatch):
    fake = SimpleNamespace(
        asr_provider="auto",
        tts_provider="auto",
        siliconflow_api_key="",
        asr_base_url="https://api.siliconflow.cn/v1",
        asr_model="FunAudioLLM/SenseVoiceSmall",
        asr_timeout=30.0,
        tts_base_url="https://api.siliconflow.cn/v1",
        tts_model="FunAudioLLM/CosyVoice2-0.5B",
        tts_voice="FunAudioLLM/CosyVoice2-0.5B:anna",
        tts_timeout=30.0,
    )
    monkeypatch.setattr("app.providers.asr.get_settings", lambda: fake)
    monkeypatch.setattr("app.providers.tts.get_settings", lambda: fake)

    # ASR 没有"浏览器兜底"这种方案，没 Key 就退回 Mock
    assert get_asr_provider().name == "mock"
    # TTS 有：没 Key 时交给浏览器 speechSynthesis，服务端不合成
    assert tts_mode() == "client"
    with pytest.raises(RuntimeError):
        get_tts_provider()


def test_auto_provider_uses_siliconflow_when_key_present(monkeypatch):
    fake = SimpleNamespace(
        asr_provider="auto",
        tts_provider="auto",
        siliconflow_api_key="sk-live",
        asr_base_url="https://api.siliconflow.cn/v1",
        asr_model="FunAudioLLM/SenseVoiceSmall",
        asr_timeout=30.0,
        tts_base_url="https://api.siliconflow.cn/v1",
        tts_model="FunAudioLLM/CosyVoice2-0.5B",
        tts_voice="FunAudioLLM/CosyVoice2-0.5B:anna",
        tts_timeout=30.0,
    )
    monkeypatch.setattr("app.providers.asr.get_settings", lambda: fake)
    monkeypatch.setattr("app.providers.tts.get_settings", lambda: fake)
    monkeypatch.setattr("app.providers.asr.siliconflow.get_settings", lambda: fake)
    monkeypatch.setattr("app.providers.tts.siliconflow.get_settings", lambda: fake)

    assert get_asr_provider().name == "siliconflow"
    assert get_tts_provider().name == "siliconflow"
    assert tts_mode() == "server"
