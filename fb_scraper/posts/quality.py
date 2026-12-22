"""Ghi độ đầy đủ bình luận: giới hạn theo root khác tổng bình luận/reply đã lưu."""

from fb_scraper.common.comments import normalize_comments
from fb_scraper.storage.schema import now


class CommentBatch(list):
    def __init__(self, values=(), *, status=None, reason=None):
        super().__init__(values)
        self.status = status
        self.reason = reason


def mark_comment_quality(db, post_key, comments, requested, *, status=None):
    row = db.execute("SELECT id,comment_count FROM posts WHERE post_key=?", (post_key,)).fetchone()
    if not row:
        return
    collected = db.execute("SELECT count(*) FROM comments WHERE post_id=?", (row[0],)).fetchone()[0]
    if status is None:
        status = getattr(comments, "status", None)
    if status is None:
        roots = sum(not item.get("is_reply") for item in normalize_comments(comments))
        status = (
            "not_requested"
            if requested is not None and requested <= 0
            else "complete"
            if row[1] is not None and collected >= row[1]
            else "limit_reached"
            if requested is not None and roots >= requested
            else "partial"
        )
    reason = getattr(comments, "reason", None)
    if status == "complete" and row[1] is not None and collected < row[1]:
        status = "partial"
        reason = reason or "displayed_count_exceeds_visible"
    with db:
        db.execute(
            "UPDATE posts SET comments_collected=?,comments_requested=?,comments_status=?,"
            "comments_last_scanned_at=?,metadata=json_set(metadata,'$.comment_scan_reason',?,"
            "'$.comments_requested_all',json(?)) WHERE id=?",
            (
                collected,
                0 if requested is None else requested,
                status,
                now(),
                reason,
                "true" if requested is None else "false",
                row[0],
            ),
        )
