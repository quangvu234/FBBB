"""Dấu phương pháp được suy ra từ kết quả đã lưu, không từ lựa chọn crawl hay nhãn duyệt."""
import json


def attach(db, items):
    if not items:
        return
    identities = list(dict.fromkeys(item.get("id", item.get("post_id")) for item in items))
    marks = ",".join("?" for _ in identities)
    by_id = {identity: {"analysis_methods": []} for identity in identities}
    exists = lambda name: db.execute("SELECT 1 FROM sqlite_master WHERE name=?", (name,)).fetchone()
    if exists("groq_assessments"):
        for identity, raw, model, at, version, current in db.execute(
                "SELECT a.post_id,a.result,a.model,a.created_at,a.data_version,p.data_version "
                "FROM groq_assessments a JOIN posts p ON p.id=a.post_id "
                "WHERE a.id IN (SELECT max(id) FROM groq_assessments "
                f"WHERE post_id IN ({marks}) GROUP BY post_id)", identities):
            try:
                label = json.loads(raw)["suggested_label"]
                if label not in {"scam", "legit", "uncertain"}:
                    continue
            except (ValueError, KeyError, TypeError):
                continue
            stale = version != current
            by_id[identity]["ai_assessment"] = {"label": label, "model": model, "stale": stale}
            by_id[identity]["analysis_methods"].append({"method": "ai", "analyzed_at": at,
                                                       "model": model, "stale": stale})
    for item in items:
        item.update(by_id[item.get("id", item.get("post_id"))])
