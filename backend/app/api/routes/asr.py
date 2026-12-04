"""语音入口：音频 → 文字。

链路和文字完全一致：转写结果直接进 `/api/chat`，下游不区分"说的"还是"打的"。
真实识别走硅基流动（SILICONFLOW_API_KEY）；没配 Key 就是 Mock，返回固定文本。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, UploadFile

from app.api.deps import get_current_coach_id
from app.providers.asr import ASRError, asr_provider_name, get_asr_provider
from app.providers.asr.audio import normalize_audio
from app.services.errors import ServiceUnavailable, ValidationError

router = APIRouter(prefix="/asr", tags=["asr"])

MAX_AUDIO_BYTES = 10 * 1024 * 1024


@router.get("/status")
def status() -> dict:
    """前端据此决定录音按钮是否显示"识别中"文案，以及是否提示未配置。"""
    return {"provider": asr_provider_name(), "max_bytes": MAX_AUDIO_BYTES}


@router.post("/transcribe")
async def transcribe(
    file: UploadFile = File(..., description="语音片段（webm/m4a/mp3/wav）"),
    _coach_id: int = Depends(get_current_coach_id),
) -> dict:
    content = await file.read()
    if not content:
        raise ValidationError("音频为空")
    if len(content) > MAX_AUDIO_BYTES:
        raise ValidationError("音频太大（上限 10MB）")

    audio, filename = normalize_audio(content, file.filename or "audio.webm")
    provider = get_asr_provider()
    try:
        transcript = provider.transcribe(audio, filename)
    except ASRError as exc:
        raise ServiceUnavailable(f"语音识别失败：{exc.message}") from exc

    body = {
        "text": transcript.text,
        "provider": transcript.provider,
        "filename": file.filename,
    }
    if transcript.provider == "mock":
        body["note"] = "ASR 为 Mock：在 .env 填 SILICONFLOW_API_KEY 后自动切到真实识别"
    return body
