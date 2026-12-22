"""Mức hiển thị sau đánh giá và kết quả phân tích ban đầu của từng bài."""

from fb_scraper.storage.ai_reviews import LATEST_REVIEW, REVIEWED_LEVEL
from fb_scraper.web.dashboard.scope import POST_DAY

AI_METRICS = (
    "analyzed",
    "ai_analyzed",
    "ai_needs_verification",
    "ai_no_claims",
    "ai_insufficient_data",
    "ai_stale",
    "ai_missing_evidence",
    "flagged",
    "editorial_analyzed",
    "editorial_alert",
    "editorial_context",
    "editorial_insufficient",
    "editorial_clear",
    "editorial_pending",
)

PENDING_ALERT = (
    "ai_current AND ai_version='editorial-alert-v1' AND editorial_decision='ALERT' "
    "AND coalesce(review_verdict,'pending') NOT IN ('correct','incorrect')"
)


def selected(scope):
    from fb_scraper.analysis.ai.editorial_contract import PROMPT_VERSION

    profile_filter = f"AND x.prompt_version='{PROMPT_VERSION}'"
    where, args = scope.posts()
    sql = f"""WITH latest_ai AS (
        SELECT a.*,CASE WHEN json_valid(a.result) THEN a.result ELSE '{{}}' END AS payload
        FROM ai_assessments a WHERE a.id=(SELECT max(x.id) FROM ai_assessments x WHERE x.post_id=a.post_id {profile_filter})
    ), base AS (
        SELECT p.id,p.post_key,p.author,p.content,p.source_id,{POST_DAY} AS day,p.comments_status,
          a.id AS ai_id,a.model AS ai_model,a.created_at AS ai_at,
          a.id=(SELECT max(newer.id) FROM ai_assessments newer WHERE newer.post_id=p.id) AS ai_latest,
          v.id AS review_id,v.verdict AS review_verdict,v.reviewer AS review_reviewer,v.note AS review_note,v.reviewed_at AS review_at,
          json_extract(a.payload,'$.intent') AS ai_intent,
          json_extract(a.payload,'$.analysis_version') AS ai_version,
          json_extract(a.payload,'$.scoring.risk') AS risk_score,
          json_extract(a.payload,'$.scoring.confidence') AS confidence_score,
          json_extract(a.payload,'$.scoring.coverage') AS coverage_score,
          json_extract(a.payload,'$.alert.decision') AS original_decision,
          {REVIEWED_LEVEL} AS editorial_decision,
          json_extract(a.payload,'$.alert.priority') AS editorial_priority,
          json_extract(a.payload,'$.suggested_label') AS ai_label,
          json_extract(a.payload,'$.reason') AS ai_reason,
          coalesce(json_array_length(a.payload,'$.evidence'),0) AS ai_evidence_count,
          json_extract(a.payload,'$.evidence[0].quote') AS ai_quote,
          coalesce(a.data_version=p.data_version
            AND a.id=(SELECT max(last.id) FROM ai_assessments last WHERE last.post_id=p.id)
            AND json_extract(a.payload,'$.analysis_version')='{PROMPT_VERSION}'
            AND json_extract(a.payload,'$.alert.decision') IN ('ALERT','CONTEXT_REVIEW','NO_ALERT','INSUFFICIENT_DATA'),0) AS ai_current
        FROM posts p LEFT JOIN latest_ai a ON a.post_id=p.id
        {LATEST_REVIEW} WHERE {where}
    ), selected AS (
        SELECT *,ai_current AND editorial_decision='ALERT' AS flagged FROM base
    ) """
    return sql, args


def metrics(query):
    row = query(f"""SELECT count(ai_id),count(ai_id),
      count(*) FILTER (WHERE ai_current AND ai_label='needs_verification'),
      count(*) FILTER (WHERE ai_current AND ai_label='no_claims'),
      count(*) FILTER (WHERE ai_current AND ai_label='insufficient_data'),
      count(*) FILTER (WHERE ai_id IS NOT NULL AND NOT ai_current),
      count(*) FILTER (WHERE ai_current AND ai_evidence_count=0),
      count(*) FILTER (WHERE flagged),
      count(*) FILTER (WHERE ai_current AND ai_version='editorial-alert-v1'),
      count(*) FILTER (WHERE ai_current AND ai_version='editorial-alert-v1' AND editorial_decision='ALERT'),
      count(*) FILTER (WHERE ai_current AND ai_version='editorial-alert-v1' AND editorial_decision='CONTEXT_REVIEW'),
      count(*) FILTER (WHERE ai_current AND ai_version='editorial-alert-v1' AND editorial_decision='INSUFFICIENT_DATA'),
      count(*) FILTER (WHERE ai_current AND ai_version='editorial-alert-v1' AND editorial_decision='NO_ALERT'),
      count(*) FILTER (WHERE {PENDING_ALERT})
      FROM selected""").fetchone()
    return dict(zip(AI_METRICS, row))


def _items(query, condition, limit, *, offset=0, priority_order=False):
    order = (
        "CASE editorial_priority WHEN 'P1' THEN 1 WHEN 'P2' THEN 2 ELSE 3 END,"
        if priority_order
        else ""
    )
    cursor = query(
        f"""SELECT id AS post_id,post_key,author,substr(content,1,180) AS preview,
        ai_label,ai_model,ai_evidence_count,substr(ai_reason,1,300) AS ai_reason,
        substr(ai_quote,1,400) AS ai_quote,ai_version AS analysis_version,
        editorial_decision,editorial_priority,ai_id AS assessment_id,ai_latest,
        review_id,review_verdict,review_reviewer,review_note,review_at
        FROM selected WHERE {condition}
        ORDER BY {order}ai_at DESC,id DESC LIMIT ? OFFSET ?""",
        (limit, offset),
    )
    fields = [column[0] for column in cursor.description]
    items = []
    for row in cursor:
        item = dict(zip(fields, row))
        item["warning_methods"] = ["ai"]
        item["can_review"] = bool(item.pop("ai_latest"))
        review = {
            "id": item.pop("review_id"),
            "assessment_id": item["assessment_id"],
            "verdict": item.pop("review_verdict"),
            "reviewer": item.pop("review_reviewer"),
            "note": item.pop("review_note"),
            "reviewed_at": item.pop("review_at"),
        }
        item["human_review"] = review if review["id"] is not None else None
        items.append(item)
    return items


def alerts(query):
    return _items(query, "flagged", 10)


def alert_table(query, total, requested_page):
    """Unresolved editorial ALERT only; stable priority order and bounded pages."""
    size = 10
    page = min(requested_page, max(1, (total + size - 1) // size))
    return {
        "total": total,
        "page": page,
        "page_size": size,
        "items": _items(query, PENDING_ALERT, size, offset=(page - 1) * size, priority_order=True)
        if query
        else [],
    }


def groups(query, counts):
    """Thống kê riêng dữ liệu chưa đủ để chấm và ba mức nội dung."""
    categories = (
        ("ALERT", "editorial_alert"),
        ("CONTEXT_REVIEW", "editorial_context"),
        ("INSUFFICIENT_DATA", "editorial_insufficient"),
        ("NO_ALERT", "editorial_clear"),
    )
    return [
        {
            "level": "EDITORIAL_" + decision,
            "label": decision,
            "total": counts[metric],
            "items": _items(query, f"ai_current AND editorial_decision='{decision}'", 5)
            if query
            else [],
        }
        for decision, metric in categories
    ]
