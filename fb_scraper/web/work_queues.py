"""Đọc nội dung hợp nhất và danh sách cảnh báo tương thích; không gọi model."""

import unicodedata

from fb_scraper.web import data
from fb_scraper.web.dashboard import assessments
from fb_scraper.web.dashboard.scope import Scope


def listing(params):
    first = lambda key, default="": params.get(key, [default])[0]
    status = first("status", "open")
    allowed = {"open", "needs_evidence", "reviewed", "all"}
    if status not in allowed:
        raise ValueError("Trạng thái hàng chờ không hợp lệ.")
    try:
        offset, limit = int(first("offset", "0")), int(first("limit", "30"))
        if not 0 <= offset <= 1000000 or not 1 <= limit <= 100:
            raise ValueError()
    except ValueError:
        raise ValueError("Phân trang hàng chờ không hợp lệ.") from None
    priority = first("priority")
    if priority and priority not in {"P1", "P2", "P3"}:
        raise ValueError("Ưu tiên không hợp lệ.")
    scope = Scope.parse(
        {
            "period": [first("period", "all")],
            **{key: params[key] for key in ("origin", "from", "to") if key in params},
        }
    )
    cte, values = assessments.selected(scope)
    where = "ai_current AND ai_latest"
    values = list(values)
    if first("post_id"):
        try:
            identity = int(first("post_id"))
            if not 0 < identity < 2**63:
                raise ValueError()
        except ValueError:
            raise ValueError("Mã bài viết không hợp lệ.") from None
        where += " AND id=?"
        values.append(identity)
    where += " AND ai_version='editorial-alert-v1' AND editorial_decision='ALERT'"
    if status == "open":
        where += " AND coalesce(review_verdict,'pending') NOT IN ('correct','incorrect')"
    elif status == "needs_evidence":
        where += " AND review_verdict='needs_evidence'"
    elif status == "reviewed":
        where += " AND review_verdict IN ('correct','incorrect')"
    projection = (
        "ai_id AS assessment_id,id AS post_id,post_key,author,substr(content,1,200) AS preview,"
        "editorial_priority AS priority,review_verdict AS review_status,ai_at AS analyzed_at"
    )
    order = (
        "CASE editorial_priority WHEN 'P1' THEN 1 WHEN 'P2' THEN 2 ELSE 3 END,ai_at DESC,id DESC"
    )
    if priority:
        where += " AND editorial_priority=?"
        values.append(priority)
    q = first("q")[:1000].casefold()
    if q:
        where += " AND instr(casefold(coalesce(content,'')||' '||coalesce(author,'')),?)>0"
        values.append(q)
    with data.database() as db:
        if not data.has_posts(db):
            return {"items": [], "total": 0, "offset": 0, "limit": limit}
        db.execute("BEGIN")
        query = cte
        total = db.execute(
            query + "SELECT count(*) FROM selected WHERE " + where, values
        ).fetchone()[0]
        if offset >= total:
            offset = max(0, ((total - 1) // limit) * limit) if total else 0
        cursor = db.execute(
            query
            + "SELECT "
            + projection
            + " FROM selected WHERE "
            + where
            + " ORDER BY "
            + order
            + " LIMIT ? OFFSET ?",
            (*values, limit, offset),
        )
        names = [item[0] for item in cursor.description]
        return {
            "items": [dict(zip(names, row)) for row in cursor],
            "total": total,
            "offset": offset,
            "limit": limit,
        }


# So sánh theo bảng chữ cái tiếng Việt trước, dấu thanh sau.
_VI_LETTERS = "aăâbcdđeêfghijklmnoôơpqrstuưvwxyz"
_LETTER_ORDER = str.maketrans({letter: chr(97 + i) for i, letter in enumerate(_VI_LETTERS)})
_TONES = "\u0300\u0309\u0303\u0301\u0323"


def _author_key(author):
    name = " ".join((author or "").casefold().split())
    letters, tones = [], []
    for char in unicodedata.normalize("NFD", name):
        if char in _TONES and tones:
            tones[-1] = str(_TONES.index(char) + 1)
        else:
            letters.append(char)
            if not unicodedata.combining(char):
                tones.append("0")
    base = unicodedata.normalize("NFC", "".join(letters)).translate(_LETTER_ORDER)
    return base + "\0" + "".join(tones)


_NEWEST = "julianday(collected_at) DESC,id DESC"
_AUTHOR = "nullif(trim(author),'') IS NULL,author_key(author)"
_SORTS = {
    "collected_desc": _NEWEST,
    "collected_asc": "julianday(collected_at) IS NULL,julianday(collected_at),id",
    "author_asc": f"{_AUTHOR} ASC,{_NEWEST}",
    "author_desc": f"{_AUTHOR} DESC,{_NEWEST}",
}
_LEVELS = {"ALERT", "CONTEXT_REVIEW", "NO_ALERT", "INSUFFICIENT_DATA"}
_ANALYSIS_FILTERS = {
    "analysed": "ai_id IS NOT NULL",
    "unanalysed": "ai_id IS NULL",
    "stale": "ai_id IS NOT NULL AND NOT (ai_current AND ai_latest)",
    "scored": "level IS NOT NULL AND risk_score IS NOT NULL",
    "unscored": "level IS NOT NULL AND risk_score IS NULL",
}


def contents(params):
    """Áp dụng cùng bộ lọc và thứ tự cho danh sách phân trang và chọn tất cả."""
    first = lambda key, default="": params.get(key, [default])[0]
    review, level, analysis = first("review"), first("level"), first("analysis")
    order = _SORTS.get(first("sort", "collected_desc"))
    selection = first("selection")
    if (
        level and level not in _LEVELS
        or analysis and analysis not in _ANALYSIS_FILTERS
        or not order
        or selection not in {"", "all"}
    ):
        raise ValueError("Bộ lọc nội dung không hợp lệ.")
    try:
        offset, limit = int(first("offset", "0")), int(first("limit", "10"))
        if not 0 <= offset <= 1000000 or not 1 <= limit <= 100:
            raise ValueError()
    except ValueError:
        raise ValueError("Phân trang nội dung không hợp lệ.") from None
    scope = Scope.parse(
        {
            "period": [first("period", "all")],
            **{key: params[key] for key in ("origin", "from", "to") if key in params},
        }
    )
    query, values = assessments.selected(scope)
    query += """, catalog AS (
      SELECT s.*,src.source_label,p.posted_at,p.collected_at,p.last_seen_at,
        coalesce(p.comments_collected,(SELECT count(*) FROM comments c WHERE c.post_id=s.id)) AS comments_count,
        (SELECT count(*) FROM media m WHERE m.post_id=s.id AND m.media_type IN ('image','gif')) AS image_count,
        (SELECT count(*) FROM media m WHERE m.post_id=s.id AND m.media_type='video') AS video_count,
        (SELECT count(*) FROM media m WHERE m.post_id=s.id AND m.media_type='audio') AS audio_count,
        coalesce(s.ai_current AND s.ai_latest AND s.review_verdict IN ('correct','incorrect'),0) AS reviewed,
        CASE WHEN s.ai_current AND s.ai_latest AND s.ai_version='editorial-alert-v1' THEN s.editorial_decision END AS level
      FROM selected s JOIN posts p ON p.id=s.id JOIN sources src ON src.id=s.source_id
    ) """
    conditions, values = ["1=1"], list(values)
    if review in {"reviewed", "unreviewed"}:
        conditions.append("level IS NOT NULL AND reviewed=?")
        values.append(int(review == "reviewed"))
    elif review:
        decision, _, verdict = review.partition(".")
        if decision not in _LEVELS or verdict not in {"correct", "incorrect"}:
            raise ValueError("Kết quả đánh giá không hợp lệ.")
        conditions.append("level IS NOT NULL AND original_decision=? AND review_verdict=?")
        values.extend((decision, verdict))
    if level:
        conditions.append("level=?")
        values.append(level)
    if analysis:
        conditions.append(_ANALYSIS_FILTERS[analysis])
    if first("q"):
        conditions.append(
            "instr(casefold(coalesce(content,'')||' '||coalesce(author,'')||' '||coalesce(source_label,'')),?)>0"
        )
        values.append(first("q")[:1000].casefold())
    for key, column in [("source", "source_id"), ("post_id", "id")]:
        if first(key):
            try:
                identity = int(first(key))
                if not 0 < identity < 2**63:
                    raise ValueError()
            except ValueError:
                raise ValueError("Nguồn hoặc mã bài viết không hợp lệ.") from None
            conditions.append(column + "=?")
            values.append(identity)
    if first("ids"):
        ids = first("ids").split(",")
        if len(ids) > 1000 or any(not item.isdigit() or not 0 < int(item) < 2**63 for item in ids):
            raise ValueError("Danh sách bài không hợp lệ.")
        conditions.append("id IN (" + ",".join("?" for _ in ids) + ")")
        values.extend(map(int, ids))
    if first("priority"):
        if first("priority") not in {"P1", "P2", "P3"}:
            raise ValueError("Ưu tiên không hợp lệ.")
        conditions.append("editorial_priority=?")
        values.append(first("priority"))
    if first("verdict"):
        if first("verdict") != "needs_evidence":
            raise ValueError("Kết quả kiểm duyệt không hợp lệ.")
        conditions.append("ai_current AND ai_latest AND review_verdict='needs_evidence'")
    if first("stale"):
        if first("stale") != "true":
            raise ValueError("Bộ lọc phiên bản không hợp lệ.")
        conditions.append(_ANALYSIS_FILTERS["stale"])
    where = " WHERE " + " AND ".join(conditions)
    with data.database() as db:
        if not data.has_posts(db):
            return {"items": [], "total": 0, "offset": 0, "limit": limit, "sources": []}
        db.create_function("author_key", 1, _author_key, deterministic=True)
        db.execute("BEGIN")
        ordered = where + " ORDER BY " + order
        if selection == "all":
            rows = db.execute(query + "SELECT id,post_key FROM catalog" + ordered, values)
            items = [{"post_id": row[0], "post_key": row[1]} for row in rows]
            return {"items": items, "total": len(items)}
        total = db.execute(query + "SELECT count(*) FROM catalog" + where, values).fetchone()[0]
        if offset >= total:
            offset = max(0, ((total - 1) // limit) * limit) if total else 0
        cursor = db.execute(
            query
            + """SELECT id AS post_id,post_key,author,substr(content,1,200) AS preview,
            source_id,source_label,posted_at,collected_at,ai_id AS assessment_id,ai_at AS analyzed_at,
            ai_model,ai_current,ai_latest,reviewed,review_verdict AS review_status,level,
            CASE WHEN level IS NOT NULL THEN original_decision END AS original_level,
            CASE WHEN level IS NOT NULL THEN risk_score END AS risk_score,
            CASE WHEN level IS NOT NULL THEN confidence_score END AS confidence_score,
            CASE WHEN level IS NOT NULL THEN coverage_score END AS coverage_score,
            editorial_priority AS priority,image_count,video_count,audio_count,comments_count
            FROM catalog"""
            + ordered
            + " LIMIT ? OFFSET ?",
            (*values, limit, offset),
        )
        names = [column[0] for column in cursor.description]
        sources = [
            {"id": row[0], "label": row[1]}
            for row in db.execute(
                "SELECT DISTINCT s.id,s.source_label FROM sources s JOIN posts p ON p.source_id=s.id ORDER BY s.source_label"
            )
        ]
        return {
            "items": [dict(zip(names, row)) for row in cursor],
            "total": total,
            "offset": offset,
            "limit": limit,
            "sources": sources,
        }
