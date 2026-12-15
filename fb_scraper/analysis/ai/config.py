"""Cấu hình FreeLLMAPI và bảo vệ API key bằng Windows DPAPI."""
import base64
import ctypes
import json
import os
import tempfile
import threading
from ctypes import wintypes

from fb_scraper.storage import database as storage
from fb_scraper.analysis.ai import endpoints


MODELS = ("auto", "auto:scam-fast", "auto:scam-deep")
DEFAULTS = {"model": "auto", "timeout": 90, "max_input_chars": 12000,
            "redact_contacts": True, "include_author_comments": True, "auto_repair": True,
            "provider": "freellmapi", "base_url": endpoints.GATEWAY_URL}
LOCK = threading.RLock()


class Blob(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_char))]


def _dpapi(raw, decrypt=False):
    buffer = ctypes.create_string_buffer(raw)
    source = Blob(len(raw), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char)))
    target = Blob()
    library = ctypes.WinDLL("crypt32", use_last_error=True)
    function = library.CryptUnprotectData if decrypt else library.CryptProtectData
    function.argtypes = [ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.c_void_p,
                         ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(Blob)]
    function.restype = wintypes.BOOL
    if not function(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(target)):
        raise ValueError("Không mở/lưu được key bằng tài khoản Windows hiện tại.")
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    try:
        return ctypes.string_at(target.data, target.size)
    finally:
        kernel.LocalFree(target.data)


def protect(key):
    if os.name == "nt":
        return {"kind": "dpapi", "value": base64.b64encode(_dpapi(key.encode())).decode()}
    return {"kind": "private-file", "value": key}


def unprotect(record):
    if record["kind"] == "dpapi" and os.name == "nt":
        return _dpapi(base64.b64decode(record["value"]), decrypt=True).decode()
    if record["kind"] == "private-file":
        return record["value"]
    raise ValueError("Key này thuộc tài khoản/hệ điều hành khác. Hãy nhập lại key.")





def _path():
    return storage.DATA / ".ai-config.json"


def _json(path):
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(value, dict):
            raise ValueError()
        return value
    except (OSError, ValueError):
        raise ValueError("Không đọc được cấu hình AI cục bộ.") from None


def _legacy(record):
    value = {key: record.get(key, default) for key, default in DEFAULTS.items()
             if key not in {"model", "timeout", "base_url", "provider"}}
    connection = record.get("connections", {}).get("freellmapi", {})
    if not connection and record.get("provider") == "freellmapi":
        connection = record
    value.update({key: connection.get(key, DEFAULTS[key]) for key in ("model", "timeout", "base_url")})
    value["provider"] = "freellmapi"
    secret = record.get("secrets", {}).get("freellmapi")
    if secret:
        value["secret"] = secret
    return value


def _read():
    legacy = storage.DATA / ".groq-config.json"
    if _path().exists():
        value = _json(_path())
        if legacy.exists():
            legacy.unlink()
        return value
    if legacy.exists():
        value = _legacy(_json(legacy))
        _write(value)
        legacy.unlink()
        return value
    return {}


def _write(value):
    storage.DATA.mkdir(parents=True, exist_ok=True)
    descriptor, name = tempfile.mkstemp(prefix=".ai-", dir=storage.DATA)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as file:
            json.dump(value, file, ensure_ascii=False)
        os.chmod(name, 0o600)
        os.replace(name, _path())
    finally:
        if os.path.exists(name):
            os.unlink(name)


def load():
    with LOCK:
        record = _read()
        settings = {key: record.get(key, value) for key, value in DEFAULTS.items()}
        endpoints.provider_id(settings["provider"])
        settings["base_url"] = endpoints.base_url("freellmapi", settings["base_url"])
        settings["model"] = endpoints.model_id("freellmapi", settings["model"])
        secret = record.get("secret")
        fallback = os.getenv("FREELLMAPI_API_KEY", "").strip()
        settings["api_key"] = unprotect(secret) if secret else fallback
        settings["key_source"] = "local" if secret else "environment" if fallback else "none"
        return settings


def public():
    with LOCK:
        settings = load()
        return {**{key: settings[key] for key in DEFAULTS}, "configured": bool(settings["api_key"]),
                "key_source": settings["key_source"], "models": list(MODELS),
                "key_storage": "Windows DPAPI" if os.name == "nt" else "File riêng (không mã hóa)"}


def save(payload):
    with LOCK:
        record = _read()
        for key, default in DEFAULTS.items():
            value = payload.get(key, record.get(key, default))
            if key == "provider":
                value = endpoints.provider_id(value)
            if key == "model":
                value = endpoints.model_id("freellmapi", value)
            if key == "base_url":
                value = endpoints.base_url("freellmapi", value)
            if isinstance(default, bool) and not isinstance(value, bool):
                raise ValueError("Tùy chọn AI phải là true hoặc false.")
            if key in ("timeout", "max_input_chars"):
                lower, upper = (5, 90) if key == "timeout" else (2000, 20000)
                if type(value) is not int or not lower <= value <= upper:
                    raise ValueError(f"{key} phải nằm trong khoảng {lower}–{upper}.")
            record[key] = value
        key = payload.get("api_key", "")
        if not isinstance(key, str):
            raise ValueError("API key không hợp lệ.")
        key = key.strip()
        if key:
            if not 10 <= len(key) <= 512 or any(ord(char) < 33 or ord(char) > 126 for char in key):
                raise ValueError("API key không hợp lệ; kiểm tra khoảng trắng hoặc ký tự xuống dòng.")
            record["secret"] = protect(key)
        _write(record)
        return public()


def clear_key():
    with LOCK:
        record = _read()
        record.pop("secret", None)
        _write(record)
        return public()
