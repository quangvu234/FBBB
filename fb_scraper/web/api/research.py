"""API truy vết lượt cào và lịch sử phân tích tự động."""


def get(db, path, params):
    if path.startswith("/api/analysis/history/"):
        post_id = int(path.rsplit("/", 1)[-1])
        return {"assessments": _ai_history(db, post_id)}
    return None


def _ai_history(db, post_id):
    import json

    cursor = db.execute(
        "SELECT id,model,created_at,prompt_version,data_version,result FROM ai_assessments WHERE post_id=? ORDER BY id DESC",
        (post_id,),
    )
    fields = [item[0] for item in cursor.description]
    values = [dict(zip(fields, row)) for row in cursor]
    for item in values:
        item["result"] = json.loads(item["result"])
    return values
