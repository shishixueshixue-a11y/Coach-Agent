"""语音链路冒烟：TTS 合成 → 再把这段音频喂给 ASR，看回来的是不是同一句话。

用途：换 Key / 换模型 / 换音色后，一条命令确认配置真的生效（比看文档可靠）。
没有 Key 时只跑 Mock，不会报错也不会联网。

    python -m scripts.smoke_speech
    python -m scripts.smoke_speech --text "把王芳改到周四下午三点"
"""

from __future__ import annotations

import argparse
import sys

from app.providers.asr import asr_provider_name, get_asr_provider
from app.providers.tts import get_tts_provider, tts_mode, tts_provider_name


def main() -> int:
    parser = argparse.ArgumentParser(description="语音链路冒烟（TTS → ASR 回环）")
    parser.add_argument("--text", default="明天上午九点，望京两节课。", help="用于合成的测试文本")
    parser.add_argument("--save", default="", help="把合成的音频存到这个路径（如 out.mp3）")
    args = parser.parse_args()

    print(f"ASR provider = {asr_provider_name()}")
    print(f"TTS provider = {tts_provider_name()} (mode={tts_mode()})")

    if tts_mode() == "client":
        print("\nTTS 走浏览器朗读，没有服务端合成可测。")
        print("想测服务端语音，在 .env 里填 SILICONFLOW_API_KEY 后重跑。")
        return 0

    print(f"\n[1/2] 合成：{args.text}")
    speech = get_tts_provider().synthesize(args.text)
    print(f"      得到 {len(speech.audio)} 字节 {speech.media_type}（provider={speech.provider}）")
    if args.save:
        with open(args.save, "wb") as fh:
            fh.write(speech.audio)
        print(f"      已保存到 {args.save}")

    print("[2/2] 回环识别（把刚合成的音频再转回文字）")
    transcript = get_asr_provider().transcribe(speech.audio, "smoke.mp3")
    print(f"      识别结果：{transcript.text}")

    if transcript.provider == "mock":
        print("\n注意：ASR 仍是 Mock（没配 Key），上面的文字是固定值。")
        return 0

    print("\n人工核对一下：识别文本和原文本是否只差标点/数字写法。")
    print(f"  原文：{args.text}")
    print(f"  识别：{transcript.text}")
    print("  已知现象：英文缩写会掉字母（SOHO → oho），排课说中文地名更稳。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
