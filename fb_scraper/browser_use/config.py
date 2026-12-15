"""Kiểm tra gói và cấu hình trước khi bắt đầu crawl; không gọi model."""
from importlib.metadata import PackageNotFoundError, version

from fb_scraper.analysis.ai import config, endpoints

VERSION = "0.13.11"
DEFAULT_MODEL = "auto:browser-agent"


def public():
    try:
        installed = version("browser-use")
    except PackageNotFoundError:
        installed = None
    return {"installed_version": installed, "required_version": VERSION, "ready": installed == VERSION,
            "default_model": DEFAULT_MODEL}


def validate_start(engine, model=None):
    if engine == "dom":
        return None
    if engine != "browser_use":
        raise ValueError("Crawler không hợp lệ.")
    if not public()["ready"]:
        raise ValueError("Chưa có Browser Use đúng phiên bản. Chạy .venv\\Scripts\\python.exe -m pip install -r requirements-browser-use.txt")
    selected = endpoints.model_id("freellmapi", model or DEFAULT_MODEL)
    if not config.load()["api_key"]:
        raise ValueError("Browser Use cần Unified API key. Mở Phân tích → Phân tích AI để cấu hình FreeLLMAPI.")
    return selected
