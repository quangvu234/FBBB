"""Router cục bộ: quota nguyên tử, capability, circuit và fallback có giới hạn."""

import json
import math
import re
import sqlite3
import time
import uuid
from contextlib import closing
from datetime import datetime, timezone

from fb_scraper.storage import database as storage
from fb_scraper.storage.schema import now

from . import config, endpoints

TRANSIENT = {"rate_limit", "upstream_unavailable", "connection"}


def configure(rows):
    if not isinstance(rows, list) or len(rows) > 10:
        raise ValueError("Cần danh sách tối đa 10 tuyến gateway.")
    result, names = [], set()
    for row in rows:
        if not isinstance(row, dict) or not re.fullmatch(
            "[A-Za-z0-9_-]{1,64}", str(row.get("id", ""))
        ):
            raise ValueError("ID tuyến không hợp lệ.")
        if row["id"] in names:
            raise ValueError("ID tuyến phải duy nhất.")
        names.add(row["id"])
        capabilities = row.get("capabilities", ["text"])
        if (
            not isinstance(capabilities, list)
            or not capabilities
            or set(capabilities) - {"text", "vision", "audio", "video"}
        ):
            raise ValueError("Capability không hợp lệ.")
        provider = endpoints.provider_id(row.get("provider", "freellmapi"))
        value = {
            "id": row["id"],
            "provider": provider,
            "model": endpoints.model_id(provider, row.get("model")),
            "base_url": endpoints.base_url(provider, row.get("base_url")),
            "capabilities": capabilities,
            "enabled": row.get("enabled", True),
        }
        if type(value["enabled"]) is not bool:
            raise ValueError("enabled phải là boolean.")
        for name, default, lower, upper in [
            ("daily_requests", 100, 1, 100000),
            ("daily_tokens", 1000000, 1, 100000000),
            ("circuit_threshold", 3, 1, 20),
            ("cooldown_seconds", 60, 1, 3600),
        ]:
            number = row.get(name, default)
            if type(number) is not int or not lower <= number <= upper:
                raise ValueError(name + " nằm ngoài giới hạn.")
            value[name] = number
        if row.get("api_key"):
            secret = row["api_key"]
            if (
                not isinstance(secret, str)
                or not 10 <= len(secret) <= 512
                or any(not 33 <= ord(c) <= 126 for c in secret)
            ):
                raise ValueError("Định dạng key tuyến không hợp lệ.")
            value["secret"] = config.protect(secret)
        result.append(value)
    path = storage.DATA / ".ai-routes.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(".ai-routes-" + uuid.uuid4().hex + ".tmp")
    temporary.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    temporary.replace(path)
    return public()


def load():
    path = storage.DATA / ".ai-routes.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else []


def public():
    return [{key: value for key, value in row.items() if key != "secret"} for row in load()]


def reserve(route, capability, payload):
    from .client import AIError

    identity, day = uuid.uuid4().hex, datetime.now(timezone.utc).date().isoformat()
    estimate = max(
        1, len(json.dumps(payload, ensure_ascii=False)) // 3 + int(payload.get("max_tokens", 4096))
    )
    with closing(sqlite3.connect(storage.DB_PATH, timeout=30)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        circuit = db.execute(
            "SELECT open_until FROM provider_circuits WHERE route_id=?", (route["id"],)
        ).fetchone()
        if circuit and circuit[0] > time.time():
            remaining = max(1, math.ceil(circuit[0] - time.time()))
            raise AIError(
                f"Tuyến tạm nghỉ {remaining} giây do các lỗi kết nối/gateway trước đó. Hết thời gian này, bạn có thể bấm Phân tích lại.",
                "circuit_open",
                remaining,
            )
        count, tokens = db.execute(
            "SELECT count(*),coalesce(sum(coalesce(total_tokens,reserved_tokens)),0) FROM model_calls WHERE route_id=? AND day=?",
            (route["id"], day),
        ).fetchone()
        if count >= route["daily_requests"] or tokens + estimate > route["daily_tokens"]:
            raise AIError("Đã chạm trần ngày của tuyến AI.", "daily_cap")
        db.execute(
            "INSERT INTO model_calls(id,route_id,day,capability,requested_model,status,reserved_tokens,started_at) VALUES(?,?,?,?,?,'reserved',?,?)",
            (identity, route["id"], day, capability, route["model"], estimate, now()),
        )
    return identity


def finish(identity, route, started, *, response=None, error=None):
    usage = (response or {}).get("usage") or {}
    tokens = usage.get("total_tokens") if isinstance(usage, dict) else None
    if type(tokens) is not int or tokens < 0:
        tokens = None
    uncertain = error is not None and getattr(error, "code", "") in {
        "timeout",
        "response_envelope",
        "response_incomplete",
    }
    with closing(sqlite3.connect(storage.DB_PATH, timeout=30)) as db, db:
        db.execute(
            "UPDATE model_calls SET status=?,total_tokens=?,served_model=?,finished_at=?,error_code=?,elapsed_ms=? WHERE id=?",
            (
                "unknown" if uncertain else "failed" if error else "succeeded",
                None if uncertain else 0 if error else tokens,
                (response or {}).get("model"),
                now(),
                getattr(error, "code", None),
                round((time.monotonic() - started) * 1000),
                identity,
            ),
        )
        if error and getattr(error, "code", "") in TRANSIENT:
            db.execute(
                "INSERT INTO provider_circuits(route_id,failures,open_until) VALUES(?,1,0) ON CONFLICT(route_id) DO UPDATE SET failures=failures+1",
                (route["id"],),
            )
            failures = db.execute(
                "SELECT failures FROM provider_circuits WHERE route_id=?", (route["id"],)
            ).fetchone()[0]
            delay = getattr(error, "retry_after", None)
            if failures >= route["circuit_threshold"] or delay:
                db.execute(
                    "UPDATE provider_circuits SET open_until=? WHERE route_id=?",
                    (
                        time.time() + min(604800, max(route["cooldown_seconds"], delay or 0)),
                        route["id"],
                    ),
                )
        elif not error:
            db.execute("DELETE FROM provider_circuits WHERE route_id=?", (route["id"],))


def request(settings, payload, transport, capability="text", *, single_attempt=False):
    from .client import AIError

    provider = settings.get("provider", "freellmapi")
    configured = (
        [row for row in load() if row.get("provider", "freellmapi") == provider]
        if settings.get("audit_calls", False) and not settings.get("_explicit_profile")
        else []
    )
    if not configured:
        if capability != "text":
            raise AIError("Chưa cấu hình tuyến có capability phù hợp.", "capability")
        if not settings.get("audit_calls", False):
            return transport("chat/completions", settings, payload)
        configured = [
            {
                "id": "profile:" + settings["profile_id"]
                if settings.get("_explicit_profile")
                else "default"
                if provider == "freellmapi"
                else "default:" + provider,
                "provider": provider,
                "enabled": True,
                "model": settings["model"],
                "base_url": settings["base_url"],
                "capabilities": ["text"],
                "daily_requests": settings.get("daily_requests", 500),
                "daily_tokens": settings.get("daily_tokens", 1000000),
                "circuit_threshold": 3,
                "cooldown_seconds": 60,
            }
        ]
    last = None
    candidates = [
        route for route in configured if route["enabled"] and capability in route["capabilities"]
    ]
    if not candidates:
        raise AIError("Không có tuyến hỗ trợ capability yêu cầu.", "capability")
    for route in candidates[:3]:
        selected = {**settings, "base_url": route["base_url"], "model": route["model"]}
        if route.get("secret"):
            selected["api_key"] = config.unprotect(route["secret"])
        try:
            identity = reserve(route, capability, {**payload, "model": route["model"]})
        except AIError as error:
            last = error
            continue
        started = time.monotonic()
        try:
            response = transport("chat/completions", selected, {**payload, "model": route["model"]})
            if not isinstance(response, dict):
                raise AIError("Tuyến AI trả envelope không hợp lệ.", "response_envelope")
        except AIError as error:
            finish(identity, route, started, error=error)
            last = error
            if single_attempt or error.code not in TRANSIENT:
                raise  # Timeout/refusal/JSON lỗi không tự gửi lại sang provider khác.
            continue
        except Exception:
            error = AIError("Trạng thái yêu cầu AI chưa xác định; không tự gửi lại.", "timeout")
            finish(identity, route, started, error=error)
            raise error from None
        finish(identity, route, started, response=response)
        response[endpoints.INTERNAL] = {
            **response.get(endpoints.INTERNAL, {}),
            "gateway_route": route["id"],
            "call_id": identity,
        }
        return response
    raise last or AIError("Chưa có tuyến AI khả dụng.", "capability")


def profile_status(identity=None):
    """Local diagnostics only; never treat a models-list check as inference health."""
    from . import profiles

    collection = profiles.public()
    identity = identity or collection["active_id"]
    profile = next((row for row in collection["items"] if row["id"] == identity), None)
    if profile is None:
        raise ValueError("Cấu hình API không tồn tại.")
    result = {
        "profile_id": identity,
        "retry_after": 0,
        "last_error_code": None,
        "last_error_at": None,
    }
    remaining = 0
    if storage.DB_PATH.exists():
        with closing(sqlite3.connect(storage.DB_PATH, timeout=10)) as db:
            row = db.execute(
                "SELECT open_until FROM provider_circuits WHERE route_id=?",
                ("profile:" + identity,),
            ).fetchone()
            remaining = max(0, math.ceil(row[0] - time.time())) if row else 0
            last = db.execute(
                "SELECT error_code,started_at,requested_model,status FROM model_calls WHERE route_id=? ORDER BY started_at DESC LIMIT 1",
                ("profile:" + identity,),
            ).fetchone()
            if last and last[2] == profile["model"] and last[3] in {"failed", "unknown"}:
                result.update(last_error_code=last[0], last_error_at=last[1])
    if not profile["configured"]:
        result.update(
            status="missing_key",
            message="Cấu hình này chưa có API key. Nhập key cho cấu hình này rồi lưu trước khi phân tích.",
        )
    elif remaining:
        result.update(
            status="cooldown",
            retry_after=remaining,
            message=f"Tuyến tạm nghỉ {remaining} giây sau lỗi gateway/kết nối. Chờ hết thời gian rồi thử lại.",
        )
    elif result["last_error_code"]:
        result.update(
            status="ready",
            message="Hiện không bị chặn bởi thời gian tạm nghỉ. Lần gọi gần nhất gặp lỗi; yêu cầu mới vẫn phụ thuộc gateway/upstream.",
        )
    else:
        result.update(
            status="ready",
            message="Có thể gửi yêu cầu phân tích. Danh sách model không xác nhận tình trạng hoạt động của từng model.",
        )
    return result


def connection_changed(identity):
    """A replacement key/model/endpoint should not inherit the old circuit."""
    if storage.DB_PATH.exists():
        with closing(sqlite3.connect(storage.DB_PATH, timeout=10)) as db, db:
            db.execute("DELETE FROM provider_circuits WHERE route_id=?", ("profile:" + identity,))
