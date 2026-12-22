"""Điều phối phân tích bài viết và bình luận. Chỉ ghi sau khi kiểm tra bằng chứng."""

import hashlib
import sqlite3
import threading
from collections import OrderedDict
from contextlib import closing

from fb_scraper.common.progress import step
from fb_scraper.storage import database as storage
from fb_scraper.storage.schema import now

from . import (
    assessments,
    batch_scope,
    client,
    config,
    editorial,
    editorial_inputs,
    endpoints,
    gate,
    inputs,
    stages,
)

LOCK = threading.Lock()
TEXT_CACHE = OrderedDict()


def fingerprint(value):
    return hashlib.sha256(assessments.encoded(value).encode()).hexdigest()


def _connections(payload, model):
    selected = (
        payload["stage_plan"]
        if "stage_plan" in payload
        else stages.capture(payload.get("profile_id"))
    )
    stage_snapshot = None
    if selected:
        settings, stage_snapshot = stages.resolve(
            selected, stages.detect(payload.get("post_id"))
        )
        if not settings["api_key"]:
            raise client.AIError(
                "Cấu hình cho bước phân tích nội dung chưa có API key.", "authentication"
            )
    else:
        settings = (
            config.load(payload["profile_id"])
            if payload.get("profile_id") is not None
            else config.load()
        )
    if (
        not selected
        and payload.get("profile_revision") is not None
        and payload["profile_revision"] != settings.get("profile_revision")
    ):
        raise client.AIError(
            "Cấu hình API của hàng đợi đã thay đổi. Hãy tạo lượt mới để chọn cấu hình hiện tại.",
            "configuration_changed",
        )
    if model is not None:
        settings = {**settings, "model": endpoints.model_id(settings["provider"], model)}
        if stage_snapshot:
            stage_snapshot = {**stage_snapshot, "primary": stages.metadata(settings)}
    return settings, stage_snapshot


def prepare(payload, settings):
    """Dùng cùng cách chuẩn bị cho bản xem trước và nội dung gửi đi."""
    return editorial_inputs.prepare(inputs.prepare(payload, settings), payload, settings)


def _record(response, settings, prepared, snapshot, cache_key, system_prompt, prompt_hash):
    post_id = prepared["post_id"]
    if response.get("routing"):
        snapshot = {**snapshot, "routing": response["routing"]}
    if response.get("processing"):
        snapshot = {**snapshot, "response_processing": response["processing"]}
    record = {
        **{key: response[key] for key in ("result", "model", "usage")},
        "post_id": post_id,
        "data_version": prepared["data_version"],
        "created_at": now(),
        "requested_model": settings["model"],
        "prompt_version": editorial.PROMPT_VERSION,
        "prompt_hash": prompt_hash,
        "input_hash": fingerprint(prepared["segments"]),
        "cache_key": cache_key,
        "config_snapshot": snapshot,
        "input_snapshot": prepared,
        "provider": settings["provider"],
        "served_provider": response.get("routing", {}).get("served_provider"),
        "prompt_text": system_prompt,
        "kb_snapshot": prepared.get("kb_snapshot", {}),
        "lexicon_version": prepared.get("lexicon_version"),
        "supersedes_id": None,
    }
    return record


def _run(payload, model):
    settings, stage_snapshot = _connections(payload, model)
    prepared = prepare(payload, settings)
    post_id = prepared["post_id"]
    plan = editorial.request_contract()
    skip_inference = False
    if payload.get("automatic"):
        decision = gate.decide(prepared, settings)
        skip_inference = decision["decision"] == "skip"
        with closing(sqlite3.connect(storage.DB_PATH, timeout=30)) as db:
            gate.record(db, prepared, fingerprint(prepared["segments"]), decision)
    snapshot = {key: settings[key] for key in config.DEFAULTS}
    if settings.get("_explicit_profile"):
        snapshot.update(
            {
                key: settings[key]
                for key in ("profile_id", "profile_name", "profile_revision")
                if key in settings
            }
        )
    if stage_snapshot:
        snapshot["stage_routing"] = stage_snapshot
    system_prompt = plan["system_prompt"] + "\n" + plan["wire_instructions"]
    prompt_hash = fingerprint({"prompt": system_prompt, "contract": plan, "rules": plan["rules"]})
    cache_key = fingerprint(
        {
            "input": prepared,
            "config": snapshot,
            "prompt": prompt_hash,
            "evidence_validator": "media-registry-v1",
        }
    )
    if not payload.get("force"):
        cached = (
            TEXT_CACHE.get(cache_key)
            if post_id is None
            else assessments.cached_result(post_id, cache_key)
        )
        if cached:
            return {**cached, "cached": True}

    if skip_inference:
        response = editorial.preflight(prepared, plan)
    else:
        step("post", settings["model"])
        response = client.analyze(
            {**settings, "_editorial_contract": plan}, prepared["segments"], context=prepared
        )
    step("saving")
    snapshot["request_contract"] = plan
    record = _record(response, settings, prepared, snapshot, cache_key, system_prompt, prompt_hash)
    if post_id is None:
        TEXT_CACHE[cache_key] = record
        while len(TEXT_CACHE) > 32:
            TEXT_CACHE.popitem(last=False)
        stale = False
    else:
        stale = assessments.save(record)
    return {**record, "cached": False, "stale": stale}


def analyze(payload, *, model=None):
    for flag in ("skip_existing", "include_stale", "automatic", "force"):
        if type(payload.get(flag, False)) is not bool:
            raise ValueError(flag + " phải là true hoặc false.")
    if not LOCK.acquire(blocking=False):
        raise client.AIError(
            "Đang có một yêu cầu phân tích khác. Hãy chờ kết quả trước khi gửi tiếp.", "busy"
        )
    try:
        if payload.get("skip_existing"):
            post_id = payload.get("post_id")
            if type(post_id) is not int or post_id < 1:
                raise ValueError("ID bài viết không hợp lệ.")
            with inputs.connect() as db:
                if not batch_scope.is_pending(db, post_id, payload.get("include_stale", False)):
                    return {
                        "cached": True,
                        "already_analyzed": True,
                        "usage": {},
                        "post_id": post_id,
                    }
        return _run(payload, model)
    finally:
        LOCK.release()
