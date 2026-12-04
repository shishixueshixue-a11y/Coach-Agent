"""语音合成入口：文字 → 音频字节。

默认由浏览器 `speechSynthesis` 朗读（`TTS_PROVIDER=auto` 且未配 Key 时 mode=client），
配了 SILICONFLOW_API_KEY 后自动切到服务端合成，前端只改播放源、不改业务逻辑。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.api.deps import get_current_coach_id
from app.config import get_settings
from app.providers.tts import TTSError, get_tts_provider, tts_mode, tts_provider_name
from app.services.errors import ServiceUnavailable, ValidationError

router = APIRouter(prefix="/tts", tags=["tts"])

MAX_CHARS = 500


class SpeakRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=MAX_CHARS)
    voice: str | None = None


@router.get("/status")
def status() -> dict:
    settings = get_settings()
    return {
        "mode": tts_mode(),
        "provider": tts_provider_name(),
        "voice": settings.tts_voice,
        "model": settings.tts_model,
        "max_chars": MAX_CHARS,
    }


@router.post("/speak")
def speak(payload: SpeakRequest, _coach_id: int = Depends(get_current_coach_id)) -> Response:
    if tts_mode() == "client":
        return JSONResponse(
            status_code=501,
            content={
                "code": "TTS_CLIENT_SIDE",
                "message": "当前由浏览器朗读（TTS_PROVIDER=browser），无需调用服务端",
            },
        )

    text = payload.text.strip()
    if not text:
        raise ValidationError("待合成文本为空")

    try:
        speech = get_tts_provider().synthesize(text)
    except TTSError as exc:
        raise ServiceUnavailable(f"语音合成失败：{exc.message}") from exc

    return Response(
        content=speech.audio,
        media_type=speech.media_type,
        headers={
            "X-TTS-Provider": speech.provider,
            "Cache-Control": "no-store",
        },
    )
