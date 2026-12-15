"""Kết quả AI mới nhất và cảnh báo; không sử dụng điểm luật hay nhãn thủ công."""
from fb_scraper.web.dashboard.scope import POST_DAY

AI_METRICS = ("analyzed", "ai_analyzed", "ai_scam", "ai_legit", "ai_uncertain", "ai_stale", "ai_missing_evidence", "flagged")


def selected(scope):
    where, args = scope.posts()
    sql = f"""WITH latest_ai AS (
        SELECT a.*,CASE WHEN json_valid(a.result) THEN a.result ELSE '{{}}' END AS payload
        FROM groq_assessments a WHERE a.id=(SELECT max(x.id) FROM groq_assessments x WHERE x.post_id=a.post_id)
    ), base AS (
        SELECT p.id,p.post_key,p.author,p.content,p.source_id,{POST_DAY} AS day,p.comments_status,
          a.id AS ai_id,a.model AS ai_model,a.created_at AS ai_at,
          json_extract(a.payload,'$.intent') AS ai_intent,
          json_extract(a.payload,'$.suggested_label') AS ai_label,
          json_extract(a.payload,'$.reason') AS ai_reason,
          coalesce(json_array_length(a.payload,'$.evidence'),0) AS ai_evidence_count,
          json_extract(a.payload,'$.evidence[0].quote') AS ai_quote,
          coalesce(a.data_version=p.data_version AND json_extract(a.payload,'$.suggested_label') IN ('scam','legit','uncertain'),0) AS ai_current
        FROM posts p LEFT JOIN latest_ai a ON a.post_id=p.id WHERE {where}
    ), selected AS (
        SELECT *,ai_current AND ai_label='scam' AS flagged FROM base
    ) """
    return sql, args


def metrics(query):
    row = query("""SELECT count(*) FILTER (WHERE ai_current),count(*) FILTER (WHERE ai_current),
      count(*) FILTER (WHERE ai_current AND ai_label='scam'),
      count(*) FILTER (WHERE ai_current AND ai_label='legit'),
      count(*) FILTER (WHERE ai_current AND ai_label='uncertain'),
      count(*) FILTER (WHERE ai_id IS NOT NULL AND NOT ai_current),
      count(*) FILTER (WHERE ai_current AND ai_evidence_count=0),
      count(*) FILTER (WHERE flagged) FROM selected""").fetchone()
    return dict(zip(AI_METRICS, row))


def _items(query, condition, limit):
    rows = query(f"""SELECT id,post_key,author,substr(content,1,180),ai_label,ai_model,ai_evidence_count,
         substr(ai_reason,1,300),substr(ai_quote,1,400)
         FROM selected WHERE {condition} ORDER BY ai_at DESC,id DESC LIMIT {limit}""")
    return [{"post_id": identity, "post_key": key, "author": author, "preview": preview,
             "ai_label": label, "ai_model": model, "ai_evidence_count": evidence,
             "ai_reason": reason, "ai_quote": quote, "warning_methods": ["ai"]}
            for identity, key, author, preview, label, model, evidence, reason, quote in rows]


def alerts(query):
    return _items(query, "flagged", 10)


def groups(query, counts):
    """Ba mức hiển thị suy ra từ nhận định AI, giữ cả nhóm chưa chắc chắn."""
    return [{"level": level, "label": label, "total": counts[metric],
             "items": _items(query, f"ai_current AND ai_label='{label}'", 5) if query else []}
            for level, label, metric in (("HIGH", "scam", "ai_scam"),
                                         ("MEDIUM", "uncertain", "ai_uncertain"),
                                         ("LOW", "legit", "ai_legit"))]
