"""One page catalog, shell and navigation for all four collection workspaces."""

from html import escape

from fb_scraper.web.assets import TEMPLATES

PAGES = {
    "runs": ("/", "Lượt thu thập", "Thu thập nội dung"),
    "sources": ("/collect/sources", "Nguồn theo dõi", "Nguồn theo dõi"),
    "keywords": ("/collect/keywords", "Từ khóa tìm kiếm", "Từ khóa tìm kiếm"),
    "history": ("/history", "Lịch sử thu thập", "Lịch sử thu thập"),
}


def render_page(path):
    normalized = path.rstrip("/") or "/"
    key = next((key for key, row in PAGES.items() if row[0] == normalized), None)
    if key is None:
        return None
    _url, _label, title = PAGES[key]
    links = []
    for name, (url, label, _title) in PAGES.items():
        current = ' aria-current="page"' if name == key else ""
        links.append(f'<a href="{url}"{current}>{escape(label)}</a>')
    actions = (
        '<div class="page-actions" data-browser-controls></div>'
        if key == "runs"
        else (
            '<button id="refresh-history" class="secondary-button" type="button"><span data-icon="refresh"></span>Làm mới</button>'
            if key == "history"
            else ""
        )
    )
    values = {
        "page_key": key,
        "title": escape(title),
        "actions": actions,
        "navigation": '<nav class="workspace-tabs" aria-label="Chức năng thu thập">'
        + "".join(links)
        + "</nav>",
        "content": (TEMPLATES / "collect" / (key + ".html")).read_text(encoding="utf-8"),
    }
    if key != "history":
        folder = TEMPLATES / "collect"
        values["content"] += (folder / "config.html").read_text(encoding="utf-8")
        values["summary"] = (folder / "summary.html").read_text(encoding="utf-8")
        if key in ("sources", "keywords"):
            values["schedule"] = (folder / "schedule.html").read_text(encoding="utf-8")
    template = (TEMPLATES / "collect" / "workspace.html").read_text(encoding="utf-8")
    for name, value in values.items():
        template = template.replace("{{" + name + "}}", value)
    return template.encode("utf-8")
