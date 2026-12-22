"""Gateway OpenAI tương thích; không redirect, không log key."""

import json
import math
import re
import socket
import time
from datetime import timezone
from email.utils import parsedate_to_datetime
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from . import endpoints, transport_response


class AIError(ValueError):
    def __init__(self, message, code="ai_error", retry_after=None):
        self.code = code
        self.retry_after = retry_after
        super().__init__(message)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *_args, **_kwargs):
        return None


def _model_denied(error):
    """Chỉ phân loại; không hiển thị lại body upstream có thể chứa key/nội dung."""
    try:
        value = json.loads(error.read(16384))
        detail = value.get("error", {})
        message = detail.get("message", "") if isinstance(detail, dict) else ""
        return isinstance(message, str) and bool(
            re.search(r"not allowed.{0,120}model|model.{0,120}not allowed", message, re.I)
        )
    except (ValueError, OSError, AttributeError):
        return False


def request(path, settings, payload=None):
    provider = endpoints.provider_id(settings.get("provider", "freellmapi"))
    root = endpoints.base_url(
        provider, settings.get("base_url", endpoints.PROVIDERS[provider]["base_url"])
    )
    name = endpoints.PROVIDERS[provider]["name"]
    key = settings["api_key"]
    if not key:
        raise AIError(f"Chưa có API key {name}. Hãy lưu key trong phần Kết nối.")
    if (
        not isinstance(key, str)
        or not 10 <= len(key) <= 512
        or any(ord(char) < 33 or ord(char) > 126 for char in key)
    ):
        raise AIError("Định dạng API key không hợp lệ. Hãy nhập lại trong phần Kết nối.")
    # Explicitly request a complete response; some gateways still return SSE.
    if payload is not None and path == "chat/completions":
        payload = {**payload, "stream": False}
    body = json.dumps(payload, ensure_ascii=False).encode() if payload is not None else None
    if path not in {"models", "models?available=true", "chat/completions"}:
        raise AIError("Đường dẫn API AI không hợp lệ.")
    req = Request(
        root + "/" + path,
        data=body,
        headers={
            "Authorization": "Bearer " + key,
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "FB-Collector/1.0",
        },
    )
    try:
        handlers = [NoRedirect(), ProxyHandler({})]
        with build_opener(*handlers).open(req, timeout=settings["timeout"]) as response:
            raw = response.read(1024 * 1024 + 1)
            if len(raw) > 1024 * 1024:
                raise AIError(f"Phản hồi {name} quá lớn.")
            headers = getattr(response, "headers", None)
            value = transport_response.decode(
                raw, headers.get("Content-Type") if headers else None, name
            )
            value[endpoints.INTERNAL] = endpoints.route(
                headers.get("X-Routed-Via") if headers else None, provider
            )
            return value
    except HTTPError as error:
        if provider == "9router" and error.code == 403 and _model_denied(error):
            raise AIError(
                f"9Router không cho key này dùng model «{settings['model']}». "
                "Bấm Kiểm tra kết nối, chọn model được cấp quyền rồi lưu cấu hình.",
                "model_access",
            ) from None
        messages = {
            401: "API key không hợp lệ hoặc đã hết hiệu lực.",
            403: (
                "9Router từ chối yêu cầu (HTTP 403). Kiểm tra quyền key, model và kết nối upstream trong dashboard 9Router."
                if provider == "9router"
                else "Key không có quyền truy cập model hoặc dự án này."
            ),
            429: f"Đã chạm giới hạn {name}. Hãy chờ rồi chủ động thử lại.",
            400: f"{name} từ chối cấu hình/phản hồi JSON. Kiểm tra model và giới hạn đầu vào.",
        }
        retry_after = None
        if error.code in {429, 503}:
            try:
                delay = error.headers.get("Retry-After") or error.headers.get("retry-after", "")
                try:
                    seconds = float(delay)
                except ValueError:
                    moment = parsedate_to_datetime(delay)
                    seconds = (
                        moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)
                    ).timestamp() - time.time()
                if math.isfinite(seconds) and seconds >= 0:
                    retry_after = min(604800, max(1, math.ceil(seconds)))
            except (ValueError, TypeError, AttributeError, OverflowError):
                pass
        if error.code == 503 and retry_after:
            messages[503] = (
                f"{name} chưa sẵn sàng (HTTP 503). Gateway yêu cầu chờ {retry_after} giây (khoảng {math.ceil(retry_after / 60)} phút) trước khi thử lại."
            )
        code = {401: "authentication", 403: "authentication", 429: "rate_limit"}.get(
            error.code, "upstream_unavailable" if error.code >= 500 else "http_error"
        )
        raise AIError(
            messages.get(error.code, f"{name} trả lỗi HTTP {error.code}. Hãy thử lại sau."),
            code,
            retry_after,
        ) from None
    except (TimeoutError, socket.timeout):
        raise AIError(
            f"{name} phản hồi quá thời gian chờ; chưa có kết quả. Không tự gửi lại yêu cầu.",
            "timeout",
        ) from None
    except (URLError, OSError):
        message = f"Không kết nối được {name}. Hãy mở gateway và kiểm tra Base URL."
        raise AIError(message, "connection") from None
    except (UnicodeError, json.JSONDecodeError):
        raise AIError(f"{name} trả dữ liệu không đọc được.", "response_envelope") from None


def check_connection(settings):
    provider = settings.get("provider", "freellmapi")
    name = endpoints.PROVIDERS[endpoints.provider_id(provider)]["name"]
    result = request("models?available=true" if provider == "freellmapi" else "models", settings)
    data = result.get("data")
    if not isinstance(data, list):
        raise AIError("API AI trả danh sách model không hợp lệ.")
    models = [item.get("id") for item in data if isinstance(item, dict)]
    available = settings["model"] in models
    if provider == "freellmapi" and settings["model"].startswith("auto"):
        available = available and any(
            isinstance(model, str) and model != "fusion" and not model.startswith("auto")
            for model in models
        )
    message = (
        f"Đã kết nối {name} và tìm thấy model khả dụng. Hãy thử một bài để kiểm tra tuyến AI."
        if available
        else f"Đã kết nối {name}; chọn ID model từ danh sách trả về hoặc nhập tên combo đã tạo trong gateway."
    )
    return {
        "connected": True,
        "model_available": available,
        "models": [model for model in models if isinstance(model, str)],
        "message": message,
    }


def analyze(settings, segments, *, context=None):
    from . import editorial

    return editorial.analyze(settings, segments, context)
