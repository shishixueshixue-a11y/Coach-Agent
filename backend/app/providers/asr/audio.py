"""音频预处理：把浏览器录的 webm/opus 转成 mp3。

两个原因：
1. 硅基流动的转写接口对 webm/opus 不保证支持，mp3/wav 是最稳的；
2. 顺带统一采样率（16k 单声道），传输体积小一半以上。

ffmpeg 不存在时**不报错**，原样透传 —— 本机没装 ffmpeg 也能先跑通，服务器上装了自然生效。
"""

from __future__ import annotations

import logging
import shutil
import subprocess
import tempfile
from pathlib import Path

logger = logging.getLogger(__name__)

# 浏览器 MediaRecorder 默认就是 webm/opus；HiDPI 手机会给 m4a，那个不用转
_NEED_CONVERT = {".webm", ".ogg", ".opus", ".weba"}


def normalize_audio(data: bytes, filename: str) -> tuple[bytes, str]:
    """返回 (音频字节, 文件名)。转码失败时原样返回，让上游决定怎么处理。"""
    suffix = Path(filename or "").suffix.lower()
    if suffix not in _NEED_CONVERT:
        return data, filename

    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        logger.warning("未找到 ffmpeg，跳过转码，直接透传 %s", filename)
        return data, filename

    with tempfile.TemporaryDirectory(prefix="coach-asr-") as tmp:
        src = Path(tmp) / f"in{suffix}"
        dst = Path(tmp) / "out.mp3"
        src.write_bytes(data)
        try:
            subprocess.run(
                [ffmpeg, "-y", "-i", str(src), "-ar", "16000", "-ac", "1", "-b:a", "64k", str(dst)],
                capture_output=True,
                timeout=30,
                check=True,
            )
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError) as exc:
            logger.warning("音频转码失败（按原格式上传）：%s", exc)
            return data, filename

        return dst.read_bytes(), "out.mp3"
