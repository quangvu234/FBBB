"""FreeLLMAPI cục bộ; không redirect, không log key."""
import json
import math
import socket
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from .contracts import ResponseValidationError, SYSTEM_PROMPT, response_format, validate
from fb_scraper.analysis.ai import endpoints, responses, repair
from fb_scraper.analysis.ai.responses import catalog, wire_segments



class AIError(ValueError):
    def __init__(self, message, code="ai_error", retry_after=None):
        self.code = code
        self.retry_after = retry_after
        super().__init__(message)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *_args, **_kwargs):
        return None


def request(path, settings, payload=None):
    provider = endpoints.provider_id(settings.get("provider", "freellmapi"))
    root = endpoints.base_url(provider, settings.get("base_url", endpoints.GATEWAY_URL))
    name = "FreeLLMAPI"
    key = settings["api_key"]
    if not key:
        raise AIError(f"Chưa có API key {name}. Hãy lưu key trong phần Kết nối.")
    if not isinstance(key, str) or not 10 <= len(key) <= 512 or any(ord(char) < 33 or ord(char) > 126 for char in key):
        raise AIError("Định dạng API key không hợp lệ. Hãy nhập lại trong phần Kết nối.")
    body = json.dumps(payload, ensure_ascii=False).encode() if payload is not None else None
    if path not in {"models", "models?available=true", "chat/completions"}:
        raise AIError("Đường dẫn API AI không hợp lệ.")
    req = Request(root + "/" + path, data=body, headers={"Authorization": "Bearer " + key,
                  "Content-Type": "application/json", "User-Agent": "FB-Collector/1.0"})
    try:
        handlers = [NoRedirect(), ProxyHandler({})]
        with build_opener(*handlers).open(req, timeout=settings["timeout"]) as response:
            raw = response.read(1024 * 1024 + 1)
            if len(raw) > 1024 * 1024:
                raise AIError(f"Phản hồi {name} quá lớn.")
            value = json.loads(raw)
            if not isinstance(value, dict):
                raise AIError(f"{name} trả dữ liệu không hợp lệ.")
            headers = getattr(response, "headers", None)
            value[endpoints.INTERNAL] = endpoints.route(headers.get("X-Routed-Via") if headers else None, provider)
            return value
    except HTTPError as error:
        messages = {401: "API key không hợp lệ hoặc đã hết hiệu lực.",
                    403: "Key không có quyền truy cập model hoặc dự án này.",
                    429: f"Đã chạm giới hạn {name}. Hãy chờ rồi chủ động thử lại.",
                    400: f"{name} từ chối cấu hình/phản hồi JSON. Kiểm tra model và giới hạn đầu vào."}
        retry_after = None
        if error.code == 429:
            try:
                seconds = float(error.headers.get("retry-after", ""))
                if math.isfinite(seconds) and seconds >= 0:
                    retry_after = max(1, seconds)
            except (ValueError, TypeError, AttributeError):
                pass
        code = {401: "authentication", 403: "authentication", 429: "rate_limit"}.get(
            error.code, "upstream_unavailable" if error.code >= 500 else "http_error")
        raise AIError(messages.get(error.code, f"{name} trả lỗi HTTP {error.code}. Hãy thử lại sau."),
                        code, retry_after) from None
    except (TimeoutError, socket.timeout):
        raise AIError(f"{name} phản hồi quá thời gian chờ; chưa có kết quả. Không tự gửi lại yêu cầu.", "timeout") from None
    except (URLError, OSError):
        message = "Không kết nối được FreeLLMAPI. Hãy mở ứng dụng và kiểm tra Base URL."
        raise AIError(message, "connection") from None
    except (UnicodeError, json.JSONDecodeError):
        raise AIError(f"{name} trả dữ liệu không đọc được.") from None


def test_connection(settings):
    result = request("models?available=true", settings)
    data = result.get("data")
    if not isinstance(data, list):
        raise AIError("API AI trả danh sách model không hợp lệ.")
    models = [item.get("id") for item in data if isinstance(item, dict)]
    available = settings["model"] in models
    if settings["model"].startswith("auto"):
        available = available and any(isinstance(model, str) and model != "fusion" and
                                      not model.startswith("auto") for model in models)
    message = ("Đã kết nối FreeLLMAPI và tìm thấy model khả dụng. Hãy thử một bài để kiểm tra tuyến AI."
               if available else "Đã kết nối FreeLLMAPI; hãy bật model và cấu hình key upstream trong gateway.")
    return {"connected": True, "model_available": available,
            "models": [model for model in models if isinstance(model, str)],
            "message": message}


def analyze(settings, segments):
    quotes = catalog(segments)
    payload = {"model": settings["model"], "temperature": 0, "max_tokens": 4096,
               "response_format": response_format(quotes), "messages": [
                   {"role": "system", "content": SYSTEM_PROMPT},
                   {"role": "user", "content": json.dumps({"segments": wire_segments(segments, quotes)}, ensure_ascii=False)}]}
    response = request("chat/completions", settings, payload)
    attempts = []
    for index in range(2 if settings.get("auto_repair", False) else 1):
        try:
            result = _decode(settings, response, segments)
        except AIError as error:
            if index == 0 and settings.get("auto_repair", False) and error.code in repair.REPAIRABLE:
                attempts.append(repair.attempt(response, settings, error.code))
                response = request("chat/completions", settings, repair.payload(payload, response, error.code))
                continue
            raise
        normalized = result.pop("normalized", [])
        if attempts or normalized:
            attempts.append(repair.attempt(response, settings))
            result["usage"], result["processing"] = repair.processing(attempts, normalized)
        return result


def _decode(settings, response, segments):
    try:
        choice = response["choices"][0]
        if choice.get("finish_reason") == "length":
            raise AIError("AI dừng vì hết giới hạn token, kết quả JSON chưa hoàn chỉnh. "
                            "Hãy giảm độ dài đầu vào trước khi chủ động phân tích lại.", "response_truncated")
        if choice.get("finish_reason") != "stop" or choice["message"].get("refusal"):
            raise AIError("AI chưa trả kết quả hoàn chỉnh hoặc từ chối phân tích. Chưa lưu kết quả.", "response_incomplete")
        content, normalized = responses.normalize(choice["message"]["content"], segments, catalog(segments))
        result = validate(content, segments)
        usage = response.get("usage") or {}
        if not isinstance(usage, dict):
            raise ValueError()
        usage = {key: value for key, value in usage.items()
                 if key in ("prompt_tokens", "completion_tokens", "total_tokens") and type(value) is int and value >= 0}
        model = response.get("model", settings["model"])
        route = response.get(endpoints.INTERNAL, endpoints.route(None, settings.get("provider", "freellmapi")))
        model = route.get("served_model", model)
        if not isinstance(model, str) or len(model) > 150:
            raise ValueError()
        return {"result": result, "model": model, "usage": usage, "routing": route, "normalized": normalized}
    except ResponseValidationError as error:
        raise AIError(str(error), error.code) from None
    except (KeyError, IndexError, TypeError, ValueError, AttributeError) as error:
        if isinstance(error, AIError):
            raise
        raise AIError("API AI trả gói phản hồi không đúng định dạng Chat Completions. Chưa lưu kết quả.",
                        "response_envelope") from None
