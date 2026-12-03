"""上传文件 → 学员字段草稿。

图片走视觉模型（`VisionProvider.extract_student`），PDF 走"抽文本 + 正则"：
- 扫描件（纯图片 PDF）抽不出文字，会明确提示改用拍照；
- 正则只负责"能确定的部分"（手机号、姓名、地址行），其余交给教练在弹窗里改。

为什么不把 PDF 渲染成图片再走视觉：要多一个 PDF 渲染依赖（体积大、服务器也要装），
而教练手上的登记表多数是 Word 导出的文字版 PDF，抽文本更准也更快。
"""

from __future__ import annotations

import io
import re

PHONE_RE = re.compile(r"(?<!\d)(1[3-9]\d{9})(?!\d)")
NAME_RE = re.compile(r"姓\s*名\s*[:：]?\s*([\u4e00-\u9fa5]{2,4})")
ADDRESS_LINE_HINT = re.compile(r"(省|市|区|县|路|街|号|小区|大厦|广场|公寓|院)")
ADDRESS_PREFIX = re.compile(r"^(住址|地址|接送地址|上课地址)\s*[:：]?\s*")


def read_pdf_text(data: bytes, *, max_pages: int = 5) -> str:
    """抽取 PDF 前几页的文本；不是 PDF 或解析失败会抛 ValueError。"""
    try:
        from pypdf import PdfReader
    except ImportError as exc:  # pragma: no cover - 依赖已装，兜底而已
        raise ValueError("服务端缺少 pypdf，无法解析 PDF") from exc

    try:
        reader = PdfReader(io.BytesIO(data))
        pages = [(page.extract_text() or "") for page in reader.pages[:max_pages]]
    except Exception as exc:  # noqa: BLE001 - pypdf 的异常类型很杂
        raise ValueError(f"PDF 解析失败：{exc}") from exc

    return "\n".join(pages).strip()


def parse_student_fields(text: str) -> dict:
    """从纯文本里抽姓名/手机号/地址；抽不到的字段留空。"""
    text = (text or "").strip()
    phone_match = PHONE_RE.search(text.replace(" ", ""))
    name_match = NAME_RE.search(text)

    address = ""
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if len(line) < 6 or not ADDRESS_LINE_HINT.search(line):
            continue
        if line.startswith(("姓名", "手机", "电话")):
            continue
        address = ADDRESS_PREFIX.sub("", line).strip()
        break

    return {
        "name": name_match.group(1) if name_match else "",
        "phone": phone_match.group(1) if phone_match else "",
        "address": address,
        "note": "",
    }
