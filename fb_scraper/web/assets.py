"""Danh mục tài nguyên công khai; đường dẫn URL độc lập với bố cục file trên đĩa."""
from pathlib import Path

WEB_ROOT = Path(__file__).parent
STATIC = WEB_ROOT / "static"
TEMPLATES = WEB_ROOT / "templates"

# Chỉ phục vụ các file được khai báo; không mở cả thư mục qua đường dẫn người dùng.
GROUPS = {
    "shared": "shell.js workspace.js material-ux.js styles.css redesign.css material.css favicon.svg",
    "collect": "app.js collection-options.js crawler-options.js",
    "dashboard": "dashboard.js dashboard-charts.js dashboard-ai.js dashboard.css",
    "posts": "posts.js post-detail.js comments.js",
    "history": "history.js",
    "ai": "ai.js ai-batch.js ai-result.js ai.css",
    "analysis": (
        "analysis.js analysis-overview.js analysis.css analysis-layout.css "
        "analysis-results.js analysis-config.js analysis-keywords.js "
        "analysis-actors.js analysis-provenance.js analysis-ui.js"
    ),
}
MIMES = {".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml"}
ASSETS = {
    "/": (TEMPLATES / "index.html", "text/html"),
    "/posts": (TEMPLATES / "posts.html", "text/html"),
    "/history": (TEMPLATES / "history.html", "text/html"),
    "/dashboard": (TEMPLATES / "dashboard.html", "text/html"),
}
for group, names in GROUPS.items():
    for name in names.split():
        ASSETS["/" + name] = (STATIC / group / name, MIMES[Path(name).suffix])
