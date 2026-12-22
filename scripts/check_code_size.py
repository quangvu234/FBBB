"""Thống kê độ dài Python; cảnh báo file dài để xem xét trách nhiệm, không ép tách file."""

import argparse
import sys
from pathlib import Path

DEFAULT_LIMIT = 500


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--limit", type=int, default=DEFAULT_LIMIT, help="ngưỡng cảnh báo, mặc định 500 dòng"
    )
    parser.add_argument("--strict", action="store_true", help="trả mã lỗi nếu có file vượt ngưỡng")
    args = parser.parse_args()
    if args.limit < 1:
        parser.error("--limit phải lớn hơn 0")
    project_folder = Path(__file__).resolve().parent.parent
    python_files = [project_folder / "main.py"]

    # Chỉ quét mã nguồn do project quản lý, không quét thư viện và hồ sơ Chrome.
    for folder_name in ("fb_scraper", "scripts"):
        folder = project_folder / folder_name
        for path in folder.rglob("*.py"):
            python_files.append(path)

    oversized_files = []
    for path in sorted(python_files):
        source = path.read_text(encoding="utf-8-sig")
        line_count = len(source.splitlines())
        relative_path = path.relative_to(project_folder)
        print(f"{line_count:3} dòng  {relative_path}")

        if line_count > args.limit:
            oversized_files.append(relative_path)

    if oversized_files:
        print(f"\nCác file trên {args.limit} dòng cần xem xét:")
        for path in oversized_files:
            print("  " + str(path))
        print("Chỉ tách khi có trách nhiệm độc lập; không dồn nhiều lệnh để giảm số dòng.")
        return 1 if args.strict else 0

    print(f"\nĐã kiểm tra {len(python_files)} file; không có file trên {args.limit} dòng.")
    print("Đã tính cả dòng trống và chú thích.")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
