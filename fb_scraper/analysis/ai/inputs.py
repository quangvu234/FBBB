"""Đọc nội dung, che thông tin liên hệ và giới hạn đầu vào trước khi gửi đến API."""

import json
import re
import sqlite3
import unicodedata
from contextlib import closing, contextmanager
from urllib.parse import urlsplit

from fb_scraper.analysis.author_comments import from_database
from fb_scraper.storage import database as storage

from .input_quality import select
from .media_evidence import coverage


@contextmanager
def connect():
    with closing(
        sqlite3.connect(storage.DB_PATH.resolve().as_uri() + "?mode=ro", uri=True, timeout=15)
    ) as db:
        yield db


def redact(text):
    # Chỉ thử từ đầu chuỗi ký tự hợp lệ, tránh quét lại từng hậu tố của từ dài.
    if "@" in text:
        text = re.sub(r"(?<![\w.+-])[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}", "[EMAIL]", text)
    text = re.sub(r"(?i)\b(?:https?://|www\.)[^\s<>]+", _domain, text)
    text = re.sub(r"(?<!\w)(?:\+?84|0)(?:[ .()-]*\d){8,10}(?!\d)", "[SĐT]", text)
    text = re.sub(
        r"(?i)((?:stk|số tài khoản|tài khoản ngân hàng)\s*[:=-]?\s*)(?:\d[ .-]*){6,20}",
        r"\1[STK]",
        text,
    )
    return text


def _domain(match):
    try:
        value = match.group(0)
        host = urlsplit(value if "://" in value else "https://" + value).hostname
        return "[LINK:" + (host or "không rõ") + "]"
    except ValueError:
        return "[LINK]"


def source_role(source):
    if source.startswith("kb:"):
        return "kb"
    if source.startswith("comment:"):
        return "author_comment_ocr" if ":ocr:" in source else "author_comment"
    if source.startswith("frame_ocr:"):
        return "frame_ocr"
    if source.startswith("transcript:"):
        return "transcript"
    if source.startswith("ocr:"):
        return "image_ocr"
    return "post"


def _read_images(db, identity, segments, locations):
    for key, value, kind, digest, raw in db.execute(
        "SELECT id,ocr_text,media_type,file_hash,metadata FROM media WHERE post_id=? AND ocr_text IS NOT NULL ORDER BY position,id",
        (identity,),
    ):
        source = f"ocr:{key}"
        segments.append((source, value))
        if kind in {"image", "gif"}:
            locations[source] = {
                "location": {
                    "media_id": key,
                    "kind": "image",
                    "file_hash": digest,
                    "scope": "image",
                },
                "regions": json.loads(raw).get("ocr", {}).get("regions", []),
            }


def _read_recordings(db, identity, segments, locations):
    """Chỉ lấy lần xử lý thành công mới nhất có hash khớp tệp đang lưu."""
    media_sources = {}
    rows = db.execute(
        "SELECT s.id,s.kind,s.text,s.start_ms,s.end_ms,r.id,m.id,m.file_hash,r.file_hash,s.metadata "
        "FROM media_segments s JOIN media_processing_runs r ON r.id=s.run_id "
        "JOIN media m ON m.id=r.media_id WHERE m.post_id=? AND r.status='completed' "
        "AND r.id=(SELECT max(x.id) FROM media_processing_runs x WHERE x.media_id=m.id AND x.status='completed') "
        "ORDER BY m.position,m.id,s.position",
        (identity,),
    )
    for key, kind, value, start, end, run_id, media_id, current_hash, run_hash, raw in rows:
        if current_hash != run_hash:
            continue
        source = f"{kind}:{key}"
        segments.append((source, value))
        media_sources[source] = {
            "kind": kind,
            "media_id": media_id,
            "run_id": run_id,
            "segment_id": key,
            "start_ms": start,
            "end_ms": end,
            "file_hash": run_hash,
        }
        metadata = json.loads(raw)
        location = {
            "media_id": media_id,
            "kind": "audio" if kind == "transcript" else "video_frame",
            "run_id": run_id,
            "segment_id": key,
            "file_hash": run_hash,
            "t_sec": start / 1000.0,
            "end_sec": end / 1000.0,
            "scope": "segment" if kind == "transcript" else "sampled_frame",
        }
        if kind == "frame_ocr" and metadata.get("frame_index") is not None:
            location["frame_index"] = metadata["frame_index"]
        if kind == "frame_ocr":
            frame = db.execute(
                "SELECT id,frame_index,phash FROM media_frames WHERE run_id=? AND media_id=? AND t_ms=? ORDER BY id LIMIT 1",
                (run_id, media_id, start),
            ).fetchone()
            if frame:
                location.update(frame_id=frame[0], frame_index=frame[1], frame_phash=frame[2])
        locations[source] = {"location": location, "regions": metadata.get("regions", [])}
    return media_sources


def _read_comments(db, identity, segments, locations):
    for comment in from_database(db, identity):
        prefix = f"comment:{comment['id']}"
        segments.append((prefix, comment["text"]))
        segments.extend(
            (f"{prefix}:ocr:{index}", value) for index, value in enumerate(comment["ocr_texts"])
        )
        for index, item in enumerate(comment.get("ocr_media", [])):
            if item.get("id"):
                locations[f"{prefix}:ocr:{index}"] = {
                    "location": {
                        "media_id": item["id"],
                        "kind": "image",
                        "file_hash": item.get("file_hash"),
                        "scope": "image",
                    },
                    "regions": item.get("metadata", {}).get("ocr", {}).get("regions", []),
                }


def prepare(payload, settings):

    identity = payload.get("post_id")
    text = payload.get("text", "")
    if identity is not None and text:
        raise ValueError("Chọn một bài đã lưu hoặc dán nội dung, không chọn đồng thời.")
    segments, version, locations = [], None, {}
    post_context = None
    media_sources = {}
    video_coverage = None
    image_count = 0
    empty_ocr_count = 0
    empty_reason = "missing_context"
    if identity is not None:
        if type(identity) is not int or identity < 1:
            raise ValueError("ID bài viết không hợp lệ.")
        with connect() as db:
            db.execute("BEGIN")
            row = db.execute(
                "SELECT content,data_version,is_shared,original_post_key FROM posts WHERE id=?",
                (identity,),
            ).fetchone()
            if row is None:
                raise ValueError("Bài viết không tồn tại.")
            version = row[1]
            post_context = {"is_shared": bool(row[2]), "original_post_key": row[3]}
            segments.append(("post", row[0] or ""))
            _read_images(db, identity, segments, locations)
            media_sources = _read_recordings(db, identity, segments, locations)
            if settings["include_author_comments"]:
                _read_comments(db, identity, segments, locations)
            video_coverage = coverage(db, identity)
            image_count, empty_ocr_count = db.execute(
                """SELECT count(*), count(*) FILTER (
                     WHERE json_extract(metadata, '$.ocr.status') = 'empty'
                     AND length(trim(coalesce(ocr_text, ''))) = 0
                   ) FROM media WHERE post_id=? AND media_type IN ('image','gif')""",
                (identity,),
            ).fetchone()
            if image_count:
                empty_reason = "ocr_unreadable"
    else:
        if not isinstance(text, str) or not text.strip():
            raise ValueError("Nhập nội dung cần phân tích.")
        segments.append(("post", text))

    full_segments = []
    for source, value in segments:
        value = unicodedata.normalize("NFC", value).strip()
        if settings["redact_contacts"]:
            value = redact(value)
        if not value:
            continue
        full_segments.append({"source_id": source, "text": value, **locations.get(source, {})})
    output, truncated = select(full_segments, settings["max_input_chars"])
    prepared = {
        "post_id": identity,
        "data_version": version,
        "segments": output,
        "truncated": truncated,
        "source_characters": sum(len(row["text"]) for row in full_segments),
        "image_count": image_count,
        "empty_ocr_count": empty_ocr_count,
        "characters": sum(len(row["text"]) for row in output),
        "post_context": post_context,
        "preflight_reason": None if output else empty_reason,
    }
    if video_coverage:
        prepared["media_coverage"] = video_coverage
    if settings.get("search_shadow", False):
        from fb_scraper.analysis.search_strategy import load, shadow

        lexicon = load()
        prepared["search_shadow"] = shadow(
            "\n".join(item["text"] for item in output if not item["source_id"].startswith("kb:")),
            lexicon,
        )
    for segment in output:
        segment["source_role"] = source_role(segment["source_id"])
    if media_sources:
        prepared["media_sources"] = {}
        for segment in output:
            source = segment["source_id"]
            original = segment.get("original_source_id", source)
            if original in media_sources:
                prepared["media_sources"][source] = media_sources[original]
    if settings.get("comment_sentiment_enabled", True):
        from .comment_sentiment import prepare as prepare_comments

        prepared["comment_sentiment_input"] = prepare_comments(
            identity, version, settings, settings["max_input_chars"] - prepared["characters"]
        )
    return prepared
