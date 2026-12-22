"""Trang phân tích và quản lý dữ liệu, đặt đúng module và giữ liên kết cũ."""

from html import escape
from urllib.parse import parse_qs, urlencode

from fb_scraper.web.assets import TEMPLATES

TITLES = {"media": "Media", "ai": "Phân tích", "import": "Nhập dữ liệu"}
URLS = {"ai": "/analysis/ai", "import": "/posts/import", "media": "/posts/media"}
REDIRECTS = {
    "/reports": "/dashboard",
    "/analysis/similar": "/posts",
    "/verify": "/review",
    "/analysis/knowledge": "/analysis/ai",
    "/analysis/actors": "/posts",
    "/analysis/entities": "/posts",
    "/analysis": "/analysis/ai",
    "/analysis/groq": "/analysis/ai",
    "/analysis/overview": "/dashboard",
    "/analysis/results": "/posts",
    "/analysis/review": "/posts",
    "/analysis/runs": "/history",
    "/analysis/tools": "/analysis/ai",
    "/analysis/keywords": "/collect/keywords",
    "/analysis/sources": "/collect/sources",
    "/analysis/import": "/posts/import",
}


def redirect(path, query=""):
    old = path.rstrip("/")
    params = parse_qs(query, keep_blank_values=True)
    if old in {"/review", "/review/detail"}:
        status = params.pop("status", [None])[0]
        if status in {"open", "reviewed", "needs_evidence"}:
            params.setdefault("review", ["reviewed" if status == "reviewed" else "unreviewed"])
            params.setdefault("level", ["ALERT"])
            if status == "needs_evidence":
                params["verdict"] = ["needs_evidence"]
        target = "/posts/detail" if old.endswith("/detail") or "selected" in params else "/posts"
        return target + ("?" + urlencode(params, doseq=True) if params else "")
    if old == "/posts" and any(key in params for key in ("post", "post_id", "selected")):
        return "/posts/detail?" + urlencode(params, doseq=True)
    if old == "/posts" and params.get("level", [""])[0] in {"UNASSESSED", "stale"}:
        value = params.pop("level")[0]
        params["analysis"] = ["unanalysed" if value == "UNASSESSED" else "analysed"]
        if value == "stale":
            params["stale"] = ["true"]
        return "/posts?" + urlencode(params, doseq=True)
    target = REDIRECTS.get(old)
    if not target:
        return None
    if old in {"/analysis/results", "/analysis/review"} and "post" in params:
        params.setdefault("post_id", params.pop("post"))
    return target + ("?" + urlencode(params, doseq=True) if params else "")


def render_page(path):
    key = next((key for key, url in URLS.items() if url == path.rstrip("/")), None)
    if key is None:
        return None
    title = TITLES[key]
    module = "posts" if key in {"import", "media"} else "analysis"
    actions = (
        '<a class="secondary-button" href="/posts">Xem kết quả trong Data</a>'
        if key == "ai"
        else ""
    )
    values = {
        "page_key": key,
        "module_key": module,
        "title": escape(title),
        "actions": actions,
        "content": (TEMPLATES / "analysis" / (key + ".html")).read_text(encoding="utf-8"),
    }
    template = (TEMPLATES / "workspace.html").read_text(encoding="utf-8")
    for name, value in values.items():
        template = template.replace("{{" + name + "}}", value)
    return template.encode("utf-8")
