"""上传文件解析：PDF 文本 → 字段（正则）。"""


# ---------------- 文件解析（PDF 文本 / 正则抽字段） ----------------

def test_parse_student_fields_from_text() -> None:
    from app.services.document_service import parse_student_fields

    text = (
        "学员登记表\n"
        "姓名：李小明\n"
        "手机号 13912345678\n"
        "接送地址：北京市朝阳区望京西园三区 12 号楼\n"
    )
    fields = parse_student_fields(text)
    assert fields["name"] == "李小明"
    assert fields["phone"] == "13912345678"
    assert "望京西园三区" in fields["address"]


def test_parse_student_fields_missing_values_are_empty() -> None:
    from app.services.document_service import parse_student_fields

    fields = parse_student_fields("这段文字里没有任何字段")
    assert fields == {"name": "", "phone": "", "address": "", "note": ""}
