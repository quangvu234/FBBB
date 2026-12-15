"""Các trang độc lập thuộc module Phân tích, dùng chung khung điều hướng."""
from html import escape
from fb_scraper.web.assets import TEMPLATES
PAGES = {
    "overview": ("Tổng quan phân tích", "Thống kê kết quả và bằng chứng từ AI.", ()),
    "results": ("Kết quả phân tích", "Tìm bài và xem nhận định AI cùng bằng chứng đã lưu.", (
        "Lọc theo nhận định AI hoặc trạng thái chưa phân tích.",
        "Mở bài để đọc nội dung, ảnh, OCR và kết quả AI.")),
    "ai": ("Phân tích AI", "Phân tích nội dung qua FreeLLMAPI và lưu bằng chứng đối chiếu.", (
        "Lưu Unified API key, Base URL và model/profile FreeLLMAPI.",
        "Chọn bài hoặc dán nội dung, xem trước dữ liệu sẽ gửi.",
        "Bấm phân tích; kết quả chỉ lưu khi đúng cấu trúc và khớp bằng chứng.")),
    "actors": ("Tác giả và nơi đăng", "Thống kê tác giả và nguồn theo nhận định AI.", ()),
    "entities": ("Thông tin liên hệ", "Tra cứu số điện thoại, liên kết và tài khoản được trích xuất.", ()),
    "keywords": ("Quản lý từ khóa", "Từ khóa dùng để tìm kiếm bài viết, không dùng để chấm điểm.", ()),
    "sources": ("Nguồn theo dõi", "Quản lý Trang, nhóm và hồ sơ cần thu thập.", ()),
    "import": ("Nhập dữ liệu", "Nhập CSV, JSON, JSONL hoặc SQLite; sau đó phân tích ở trang AI.", (
        "Chọn tệp tối đa 20 MB và nhập dữ liệu.",
        "Kiểm tra số dòng nhập và cảnh báo, sau đó mở Phân tích AI.")),
    "runs": ("Nhật ký thu thập", "Xem cấu hình, kết quả và lỗi của lượt thu thập.", ()),
    "tools": ("Hướng dẫn chức năng", "Chọn chức năng cần sử dụng.", ()),
}
GROUPS = (
    ("Phân tích AI", "Xem kết quả và bằng chứng.", ("ai", "results", "actors", "entities")),
    ("Chuẩn bị dữ liệu", "Thu thập và nhập thêm dữ liệu.", ("keywords", "sources", "import", "runs")),
)
ICONS = {key: "shield" for key in PAGES}


def page_url(key):
    return "/analysis" if key == "overview" else "/analysis/" + key


def directory():
    parts = ['<section class="module-start"><div><h2>Kiểm tra bài đã thu thập</h2>'
             '<p>Mở danh sách bài, xem bằng chứng và đối chiếu kết quả tự động.</p></div>'
             '<a class="primary-button" href="/analysis/results">Mở kết quả AI</a></section>']
    for title, description, keys in GROUPS:
        parts.append(f'<section class="module-group"><header><h2>{title}</h2><p>{description}</p></header>'
                     '<div class="module-cards">')
        for key in keys:
            name, purpose, _ = PAGES[key]
            parts.append(f'<a class="module-card" href="{page_url(key)}">'
                         f'<span class="module-icon" data-icon="{ICONS[key]}"></span>'
                         f'<h3>{name}</h3><p>{purpose}</p><span class="module-open">Mở chức năng</span></a>')
        parts.append('</div></section>')
    return "".join(parts)


def render_page(path):
    path = path.rstrip("/")
    key = "overview" if path == "/analysis" else path.removeprefix("/analysis/").rstrip("/")
    if key not in PAGES:
        return None
    title, description, steps = PAGES[key]
    guide = ""
    if steps:
        guide = '<details class="module-guide"><summary>Hướng dẫn sử dụng</summary><ol>'
        guide += "".join(f"<li>{escape(step)}</li>" for step in steps) + "</ol></details>"
    actions = ""
    if key in {"overview", "results"}:
        actions = ('<a class="primary-button" href="/analysis/ai">Phân tích AI</a>'
                   '<a class="secondary-button" href="/api/analysis/export" download>Xuất CSV</a>')
    breadcrumb = '<a href="/analysis">Phân tích</a>'
    if key != "overview":
        breadcrumb += '<span>/</span><span>' + escape(title) + "</span>"
    content = directory() if key == "tools" else (TEMPLATES / "analysis" / (key + ".html")).read_text(encoding="utf-8")
    values = {"page_key": key, "title": escape(title), "description": escape(description), "actions": actions,
              "breadcrumb": breadcrumb, "guide": guide, "content": content}
    template = (TEMPLATES / "analysis.html").read_text(encoding="utf-8")
    for name, value in values.items():
        template = template.replace("{{" + name + "}}", value)
    return template.encode("utf-8")
