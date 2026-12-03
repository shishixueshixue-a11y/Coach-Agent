"""通义千问 VL：真实视觉实现（dashscope OpenAI 兼容模式）。

注意 `.env` 里的模型名必须是 dashscope 的视觉模型（如 `qwen-vl-max`）。
写成其他名字会 400/404 —— 这类错误在这里被翻译成可读提示，而不是把原始 JSON 抛给用户。
"""

from __future__ import annotations

import base64
import json

import httpx

from app.providers.vision.base import VisionError

PROMPT = "提取图片中的完整地址（省市区+街道门牌），只输出地址本身，不要解释、不要加引号。"

STUDENT_PROMPT = (
    "这是学员登记表 / 驾驶证 / 名片照片。请提取字段并只输出 JSON"
    "（不要代码块、不要解释）："
    '{"name": "", "phone": "", "address": "", "note": ""}。'
    "规则：读不出来的字段留空字符串；手机号只保留 11 位数字；地址尽量补全省市区与门牌。"
)


class QwenVisionProvider:
    name = "qwen"

    def __init__(
        self,
        api_key: str,
        *,
        model: str = "qwen-vl-max",
        base_url: str = "https://dashscope.aliyuncs.com/compatible-mode/v1",
        timeout: float = 30.0,
        client: httpx.Client | None = None,
    ) -> None:
        if not api_key:
            raise VisionError("VISION_API_KEY 为空")
        self.api_key = api_key
        self.model = model
        self.base_url = base_url.rstrip("/")
        self._client = client or httpx.Client(timeout=timeout)

    def extract_student(self, image_bytes: bytes, *, filename: str = "") -> dict:
        raw = self._complete(image_bytes, STUDENT_PROMPT, filename)
        text = raw.strip()
        if text.startswith("```"):
            text = text.strip("`")
            text = text.split("\n", 1)[1] if "\n" in text else text
        start, end = text.find("{"), text.rfind("}")
        if start == -1 or end <= start:
            raise VisionError(f"模型没有返回 JSON：{raw[:120]}")
        try:
            data = json.loads(text[start : end + 1])
        except json.JSONDecodeError as exc:
            raise VisionError(f"模型返回的 JSON 无法解析：{raw[:120]}") from exc

        return {
            "name": str(data.get("name") or "").strip(),
            "phone": str(data.get("phone") or "").strip(),
            "address": str(data.get("address") or "").strip(),
            "note": str(data.get("note") or "").strip(),
        }

    def _complete(self, image_bytes: bytes, prompt: str, filename: str) -> str:
        if not image_bytes:
            raise VisionError("图片为空")

        mime = "image/png" if filename.lower().endswith(".png") else "image/jpeg"
        encoded = base64.b64encode(image_bytes).decode()
        payload = {
            "model": self.model,
            "temperature": 0,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:{mime};base64,{encoded}"},
                        },
                    ],
                }
            ],
        }
        try:
            response = self._client.post(
                f"{self.base_url}/chat/completions",
                json=payload,
                headers={"Authorization": f"Bearer {self.api_key}"},
            )
        except httpx.HTTPError as exc:
            raise VisionError(f"视觉服务不可用：{exc}") from exc

        if response.status_code != 200:
            raise VisionError(
                f"视觉模型返回 HTTP {response.status_code}：{response.text[:200]}"
                "（检查 VISION_MODEL 是否为 qwen-vl-max 这类视觉模型名）"
            )

        data = response.json()
        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError) as exc:
            raise VisionError(f"视觉模型响应结构异常：{str(data)[:200]}") from exc

        if isinstance(content, list):
            content = "".join(part.get("text", "") for part in content if isinstance(part, dict))
        return str(content).strip()

    def extract_address(self, image_bytes: bytes, *, filename: str = "") -> str:
        address = self._complete(image_bytes, PROMPT, filename).strip().strip('"').strip()
        if not address:
            raise VisionError("模型没有识别出地址，请换一张更清晰的截图")
        return address
