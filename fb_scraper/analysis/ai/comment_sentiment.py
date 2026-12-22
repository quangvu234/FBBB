"""Chọn bình luận ẩn danh, tổng hợp phản hồi từ cùng một lần phân tích bài viết."""
import unicodedata
from collections import Counter

from fb_scraper.analysis.author_comments import account_identity

from .scoring import normalized

VERSION = "comment-sentiment-joint-v1"
LABELS = ("positive", "negative", "neutral", "unclear")


def prepare(post_id, version, settings, budget):
    from .inputs import connect, redact

    value = {
        "version": VERSION,
        "post_id": post_id,
        "data_version": version,
        "collected": 0,
        "text_comments": 0,
        "selected": [],
        "characters": 0,
        "collection_status": None,
        "max_comments": settings.get("comment_sentiment_max_comments", 100),
    }
    if post_id is None:
        value["not_applicable"] = True
        return value
    with connect() as db:
        db.execute("BEGIN")
        post = db.execute(
            "SELECT data_version,comments_status,author_url,author FROM posts WHERE id=?", (post_id,)
        ).fetchone()
        if post is None or post[0] != version:
            raise ValueError(
                "Bài viết hoặc bình luận đang thay đổi. Hãy tải lại trước khi phân tích."
            )
        value["collection_status"] = post[1]
        owner = account_identity(post[2], post[3])
        for identity, raw, url, name in db.execute(
            "SELECT id,content,author_url,author FROM comments WHERE post_id=? ORDER BY id", (post_id,)
        ):
            value["collected"] += 1
            text = redact(unicodedata.normalize("NFC", raw or "").strip())
            if not text:
                continue
            value["text_comments"] += 1
            # Giữ nguyên bình luận để không làm mất ý do cắt câu.
            if len(value["selected"]) >= value["max_comments"] or len(text) > budget:
                continue
            value["selected"].append(
                {
                    "id": "c" + str(len(value["selected"]) + 1),
                    "comment_id": identity,
                    "text": text,
                    "by_author": owner is not None and account_identity(url, name) == owner,
                }
            )
            budget -= len(text)
            value["characters"] += len(text)
    return value


def summarize(snapshot, tones, findings):
    selected = snapshot["selected"]
    count = snapshot["text_comments"]
    result = {
        "version": VERSION,
        "collected": snapshot["collected"],
        "collection_status": snapshot["collection_status"],
        "text_comments": count,
        "selected": len(selected),
        "request_count": 0,
        "analyzed": 0,
        "unprocessed": count,
        "trend": None,
        "items": [],
        "counts": dict.fromkeys(LABELS, 0),
        "unique_count": 0,
        "aligned_counts": {},
        "threats": 0,
    }
    if not selected:
        result["status"] = "not_applicable" if snapshot.get("not_applicable") else (
            "not_analyzed" if count else "empty"
        )
        return result

    by_id = {row["id"]: row for row in tones}
    ids = {row["id"] for row in selected}
    if set(by_id) != ids or len(tones) != len(ids):
        return {**result, "status": "failed", "error_code": "comment_id_mismatch"}

    unique = set()
    aligned = Counter()
    for row in selected:
        item = by_id[row["id"]]
        result["items"].append(item)
        result["counts"][item["sentiment"]] += 1
        result["threats"] += int(item["threat"])
        # Vẫn thống kê thái độ, chỉ tính điểm hưởng ứng từ người đọc.
        if row.get("by_author"):
            continue
        text = normalized(row["text"])
        if not text or text in unique:
            continue
        unique.add(text)
        index = item["aligned_with"]
        if (
            index and 1 <= index <= len(findings)
            and item["sentiment"] == "negative"
            and findings[index - 1]["invites_reactions"]
            and not item["threat"]
        ):
            aligned[str(index)] += 1

    counts = result["counts"]
    winners = [label for label, total in counts.items() if total == max(counts.values())]
    return {
        **result,
        "unique_count": len(unique),
        "aligned_counts": dict(aligned),
        "status": "complete" if len(selected) == count else "partial",
        "analyzed": len(selected),
        "unprocessed": count - len(selected),
        "trend": winners[0] if len(winners) == 1 else "mixed",
    }
