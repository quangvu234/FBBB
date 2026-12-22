"""Đối tượng do người dùng xác minh. Chỉ đối chiếu URL, không ghép theo tên."""

import re
from urllib.parse import parse_qs, urlparse

from fb_scraper.common.urls import FACEBOOK_HOSTS, canonical_entity_url
from fb_scraper.storage.schema import now

ROOT = "https://www.facebook.com"
STATUSES = ("safe", "dangerous")


def subject_url(value):
    """Chuẩn hóa cả liên kết tác giả trong nhóm về cùng ID Facebook."""
    if not isinstance(value, str) or not value.strip():
        return ""
    value = value.strip()
    if value.startswith("/") and not value.startswith("//"):
        value = ROOT + value
    elif "://" not in value:
        value = "https://" + value
    try:
        parsed = urlparse(value)
    except ValueError:
        return ""
    if parsed.hostname not in FACEBOOK_HOSTS or parsed.scheme not in ("http", "https"):
        return ""
    if parsed.username or parsed.password or "story_fbid" in parse_qs(parsed.query):
        return ""
    path = parsed.path.strip("/")
    numeric = re.fullmatch(
        r"(?:(?:groups/[^/]+/user|(?:people|pages)/[^/]+)/)?([0-9]+)(?:/about)?", path
    )
    if numeric:
        return ROOT + "/profile.php?id=" + numeric[1]
    return (canonical_entity_url(value, "profile") or canonical_entity_url(value, "group")).lower()


def post_subjects(author_url, permalink):
    """Tác giả và nhóm đăng bài là hai đối tượng riêng."""
    author = subject_url(author_url)
    group = ""
    if "/groups/" in author:
        group, author = author, ""
    elif "/user/" in (author_url or ""):
        group = subject_url(author_url.split("/user/", 1)[0])
    try:
        parsed = urlparse(permalink or "")
    except ValueError:
        return author, group
    if parsed.hostname not in FACEBOOK_HOSTS:
        return author, group
    parts = parsed.path.strip("/").split("/")
    if len(parts) >= 2 and parts[0] == "groups":
        return author, subject_url("/groups/" + parts[1])
    if not author and len(parts) >= 3 and parts[1] == "posts":
        author = subject_url("/" + parts[0])
    if not author and parts[0] in {"permalink.php", "story.php"}:
        owner = parse_qs(parsed.query).get("id", [""])[0]
        if owner.isdigit():
            author = subject_url("/" + owner)
    return author, group


def change(db, payload):
    url = subject_url(payload.get("url"))
    if not url:
        raise ValueError("Nhập liên kết Facebook của tài khoản, trang hoặc nhóm.")
    status = payload.get("status")
    name = payload.get("name", "")
    if not isinstance(name, str) or len(name) > 500:
        raise ValueError("Tên đối tượng không hợp lệ.")
    with db:
        if status == "unverified":
            db.execute("DELETE FROM verified_subjects WHERE url=?", (url,))
        elif status in STATUSES:
            db.execute(
                """INSERT INTO verified_subjects(url,name,status,updated_at) VALUES(?,?,?,?)
                   ON CONFLICT(url) DO UPDATE SET
                   name=coalesce(nullif(excluded.name,''),verified_subjects.name),
                   status=excluded.status, updated_at=excluded.updated_at""",
                (url, name.strip(), status, now()),
            )
        else:
            raise ValueError("Trạng thái xác minh không hợp lệ.")
    return {"url": url, "status": status}


def listing(db, params, posts):
    order = params.get("sort", ["verified_desc"])[0]
    if order not in {"verified_desc", "alerts_desc", "alerts_asc"}:
        raise ValueError("Thứ tự sắp xếp đối tượng không hợp lệ.")
    query = params.get("q", [""])[0].strip()
    term = (subject_url(query) or query).casefold()
    status = params.get("status", [""])[0]
    post_id = params.get("post_id", [""])[0]
    page = max(1, int(params.get("page", ["1"])[0]))
    size = 20
    items = {}

    def add(url, name="", *, flagged=None):
        if not url:
            return
        entry = items.setdefault(
            url, dict(url=url, name="", count=0, alert_count=0, status="unverified", updated_at=None)
        )
        if flagged is not None:
            entry["count"] += 1
            entry["alert_count"] += int(flagged)
        if name and not entry["name"]:
            entry["name"] = name

    if db is not None:
        for name, author_url, permalink, flagged in posts:
            author, group = post_subjects(author_url, permalink)
            add(author, name, flagged=bool(flagged))
            add(group, flagged=bool(flagged))
        # Với nhóm, source_label có thể là tên người đăng bài đầu tiên.
        sources = db.execute(
            """SELECT source_ref, CASE WHEN source_type='group'
               THEN json_extract(metadata,'$.entity.name') ELSE source_label END
               FROM sources WHERE source_type IN ('profile','page','group')"""
        )
        for ref, name in sources:
            add(subject_url(ref), name)
        for url, name, label, updated in db.execute(
            "SELECT url,name,status,updated_at FROM verified_subjects"
        ):
            add(url, name)
            items[url].update(status=label, updated_at=updated)
            if name:
                items[url]["name"] = name
        if post_id:
            row = db.execute("SELECT author_url,url FROM posts WHERE id=?", (int(post_id),)).fetchone()
            keys = post_subjects(*row) if row else ()
            items = {url: items[url] for url in keys if url in items}

    matches = [
        item for item in items.values()
        if (not status or status == item["status"])
        and (term in item["name"].casefold() or term in item["url"].casefold())
    ]
    matches.sort(key=lambda item: item["updated_at"] or "", reverse=True)
    if order in {"alerts_desc", "alerts_asc"}:
        # Khi bằng số cảnh báo, giữ thứ tự xác minh gần nhất.
        matches.sort(key=lambda item: item["alert_count"], reverse=order == "alerts_desc")
    pages = max(1, (len(matches) + size - 1) // size)
    page = min(page, pages)
    return {
        "items": matches[(page - 1) * size : page * size],
        "total": len(matches),
        "page": page,
        "pages": pages,
    }
