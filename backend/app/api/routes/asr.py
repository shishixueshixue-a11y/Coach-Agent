"""语音入口（P0 Mock）：音频 → 文字。

手册要求"先做入口、Mock 即可"。真实 ASR（火山/讯飞/阿里）在 P1 接入，
接口形状保持不变：上传音频 → 返回文本，下游走与文字完全相同的理解链路。
"""

from __future__ import annotations

from fastapi import APIRouter, File, UploadFile

from app.services.errors import ValidationError

router = APIRouter(prefix="/asr", tags=["asr"])

MAX_AUDIO_BYTES = 10 * 1024 * 1024
MOCK_TEXT = "帮我查一下明天有几节课"


@router.post("/transcribe")
async def transcribe(file: UploadFile = File(..., description="语音片段（m4a/mp3/wav）")) -> dict:
    content = await file.read()
    if not content:
        raise ValidationError("音频为空")
    if len(content) > MAX_AUDIO_BYTES:
        raise ValidationError("音频太大（上限 10MB）")

    return {
        "text": MOCK_TEXT,
        "provider": "mock",
        "filename": file.filename,
        "note": "ASR 为 Mock：真实接入后这里返回识别文本，下游逻辑不变",
    }
