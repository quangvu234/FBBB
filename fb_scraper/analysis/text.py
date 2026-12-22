"""Chuẩn hóa đầu vào nhập liệu, từ khóa tìm kiếm và thông tin liên hệ.

normalize() giữ chữ có dấu; fold() tạo khóa không dấu và mở rộng viết tắt.
Không thay nội dung gốc trong database, không tính điểm hay khớp luật lừa đảo.
"""

import re
import unicodedata

ZERO_WIDTH_RE = re.compile("[​-‏⁠﻿­]")
SPACE_RE = re.compile(r"[ \t\r\f\v 　]+")
NEWLINES_RE = re.compile(r"\n{3,}")
URL_RE = re.compile(
    r"(?:https?://|www\.)[^\s<>\"']+|\b[\w-]+(?:\.[\w-]+)*\.(?:com|vn|net|org|info|xyz|top|"
    r"io|me|cc|club|online|site|shop|app|link|ly)(?:/[^\s<>\"']*)?",
    re.I,
)
# Chữ cái bị tách bằng dấu chấm/gạch/sao/khoảng trắng đơn: "n.ạ.p", "n-a-p", "z a l o".
SPLIT_LETTERS_RE = re.compile(r"\b(?:[^\W\d_][.\-_*·]){2,}[^\W\d_]\b")
SPACED_LETTERS_RE = re.compile(r"\b(?:[^\W\d_] ){3,}[^\W\d_]\b")
LEET = str.maketrans({"@": "a", "$": "s"})
TOKEN_RE = re.compile(r"[^\W_]+(?:[.,]\d+)*%?", re.U)

# Viết tắt/teencode thường gặp trong bài tuyển dụng, đầu tư (áp dụng trên chữ thường có dấu).
# Chỉ gồm viết tắt ít nhập nhằng ("hong" không có vì trùng "hoa hồng", "kh" trùng "khách hàng").
ABBREVIATIONS = {
    "ctv": "cộng tác viên",
    "nv": "nhiệm vụ",
    "ln": "lợi nhuận",
    "ib": "inbox",
    "ibx": "inbox",
    "ko": "không",
    "k0": "không",
    "hok": "không",
    "khg": "không",
    "dc": "được",
    "đc": "được",
    "dk": "đăng ký",
    "đk": "đăng ký",
    "sdt": "số điện thoại",
    "sđt": "số điện thoại",
    "tk": "tài khoản",
    "stk": "số tài khoản",
    "ck": "chuyển khoản",
    "tn": "thu nhập",
    "vnd": "đồng",
    "vnđ": "đồng",
    "zl": "zalo",
    "tele": "telegram",
    "tlg": "telegram",
    "kn": "kinh nghiệm",
    "hh": "hoa hồng",
    "sl": "số lượng",
    "mmo": "kiếm tiền online",
    "x2": "nhân đôi",
    "x3": "nhân ba",
}
ABBREVIATION_RE = re.compile(
    r"(?<![\w])("
    + "|".join(sorted(map(re.escape, ABBREVIATIONS), key=len, reverse=True))
    + r")(?![\w])"
)
# "k" đứng riêng là "không" (k cần kinh nghiệm), nhưng "500k", "500 k" là số tiền.
LONE_K_RE = re.compile(r"(?<![\w])(?<!\d )k(?![\w])")


def normalize(text):
    """NFC, bỏ ký tự vô hình, chuẩn khoảng trắng; giữ nguyên chữ hoa, dấu và xuống dòng."""
    if not text:
        return ""
    value = unicodedata.normalize("NFC", str(text))
    value = ZERO_WIDTH_RE.sub("", value)
    value = value.replace("“", '"').replace("”", '"').replace("’", "'").replace("‘", "'")
    lines = [SPACE_RE.sub(" ", line).strip() for line in value.splitlines()]
    return NEWLINES_RE.sub("\n\n", "\n".join(lines)).strip()


def _base_char(char):
    if char in "đĐ":
        return "d" if char == "đ" else "D"
    decomposed = unicodedata.normalize("NFD", char)
    return decomposed[0] if decomposed else char


def strip_accents(text):
    """Bỏ dấu từng ký tự; với chuỗi NFC không có dấu rời, độ dài được giữ nguyên."""
    return "".join(_base_char(char) for char in text if unicodedata.category(char) != "Mn")


def _join_split(match):
    return re.sub(r"[.\-_*· ]", "", match.group(0))


def lower_form(text):
    """Dạng so khớp CÓ DẤU: chữ thường, gộp chữ bị tách, mở rộng viết tắt, giữ URL.

    Dùng cho fold() để giữ cách chuẩn hóa khóa từ khóa và thông tin liên hệ ổn định.
    """
    if not text:
        return ""
    value = "".join(char for char in normalize(text).lower() if unicodedata.category(char) != "Mn")
    urls = []

    def keep_url(match):
        urls.append(match.group(0))
        return f" \x00{len(urls) - 1}\x00 "

    value = URL_RE.sub(keep_url, value)
    value = SPLIT_LETTERS_RE.sub(_join_split, value)
    value = SPACED_LETTERS_RE.sub(_join_split, value)
    value = value.translate(LEET)
    value = ABBREVIATION_RE.sub(lambda match: ABBREVIATIONS[match.group(1)], value)
    value = LONE_K_RE.sub("không", value)
    value = re.sub(r"\x00(\d+)\x00", lambda match: urls[int(match.group(1))], value)
    return SPACE_RE.sub(" ", value).strip()


def fold(text):
    """Dạng so khớp KHÔNG DẤU: "N.Ạ.P T.I.Ề.N" → "nap tien", "CTV" → "cong tac vien"."""
    return strip_accents(lower_form(text))


def tokens(text, *, folded=False):
    """Tách từ theo âm tiết (tiếng Việt viết cách nhau từng âm tiết) trên dạng fold."""
    value = text if folded else fold(text)
    return [token for token in TOKEN_RE.findall(value) if token]


def keyword_norm(text):
    """Khóa duy nhất của một từ khóa: fold + gộp khoảng trắng ("Việc  làm Online" == "viec lam online")."""
    return " ".join(tokens(text))
