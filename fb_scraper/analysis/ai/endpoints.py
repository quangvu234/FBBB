"""Kết nối FreeLLMAPI: kiểm tra endpoint/model và ghi nhận tuyến thực tế."""
import re
from urllib.parse import urlsplit


GATEWAY_URL = "http://127.0.0.1:31415/v1"


def provider_id(value):
    if value != "freellmapi":
        raise ValueError("Chỉ hỗ trợ kết nối FreeLLMAPI.")
    return value


def base_url(provider, value):
    provider_id(provider)
    if not isinstance(value, str):
        raise ValueError("Base URL không hợp lệ.")
    value = value.strip().rstrip("/")
    try:
        parsed = urlsplit(value)
        valid = (parsed.scheme == "http" and parsed.hostname in {"127.0.0.1", "localhost", "::1"}
                 and parsed.port is not None and 1 <= parsed.port <= 65535 and parsed.path == "/v1"
                 and not parsed.username and not parsed.password and not parsed.query and not parsed.fragment
                 and not any(ord(char) < 33 or ord(char) > 126 for char in value))
    except ValueError:
        valid = False
    if not valid:
        raise ValueError("FreeLLMAPI cần Base URL cục bộ dạng http://127.0.0.1:CỔNG/v1, không kèm key hoặc tham số.")
    return value


def model_id(provider, value):
    provider_id(provider)
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9@._:/+-]{1,150}", value):
        raise ValueError("Model FreeLLMAPI không hợp lệ. Dùng auto, auto:tên-profile hoặc ID model.")
    return value


INTERNAL = "_fbc_route"


def route(value, provider):
    result = {"connection": "freellmapi"}
    if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9@._:/+-]{1,240}", value):
        result["routed_via"] = value
        if "/" in value:
            result["served_provider"], result["served_model"] = value.split("/", 1)
    return result
