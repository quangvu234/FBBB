"""Danh mục tài nguyên công khai; đường dẫn URL độc lập với bố cục file trên đĩa."""

from pathlib import Path

WEB_ROOT = Path(__file__).parent
STATIC = WEB_ROOT / "static"
TEMPLATES = WEB_ROOT / "templates"

# Chỉ phục vụ các file được khai báo; không mở cả thư mục qua đường dẫn người dùng.
GROUPS = {
    "shared": (
        "shell.js workspace.js activity.js batch-cancel.js pagination.js form-ui.js material-ux.js "
        "material.css components.css workspaces.css favicon.svg"
    ),
    "collect": (
        "collect.js app.js collect-config.js keywords.js history.js collection-options.js "
        "recent-runs.js config-dialog.js schedules.js"
    ),
    "dashboard": "dashboard.js dashboard.css",
    "review": "review.js review-detail.js review-links.js review.css",
    "subjects": "subjects.js subjects.css",
    "settings": "settings.js",
    "posts": "posts.js post-detail.js comments.js media.js media-library.js media.css import.js",
    "ai": "ai.js ai-batch.js ai-result.js comment-sentiment.js ai.css",
    "analysis": "analysis.js",
}
MIMES = {".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml"}
ASSETS = {
    "/subjects": (TEMPLATES / "subjects.html", "text/html"),
    "/posts": (TEMPLATES / "review.html", "text/html"),
    "/posts/detail": (TEMPLATES / "review-detail.html", "text/html"),
    "/dashboard": (TEMPLATES / "dashboard.html", "text/html"),
    "/settings": (TEMPLATES / "settings.html", "text/html"),
    "/ai-config": (TEMPLATES / "settings.html", "text/html"),
}
for group, names in GROUPS.items():
    for name in names.split():
        ASSETS["/" + name] = (STATIC / group / name, MIMES[Path(name).suffix])
