"""Chấm từng nhận định độc lập. Không dùng điểm để kết luận vi phạm."""
import re
import unicodedata

from pydantic import BaseModel, ConfigDict, Field, model_validator

EDITORIAL = {"leader_criticism", "state_derision"}
VERIFY = {"allegation", "misinformation", "sovereignty", "impersonation", "network_abuse"}
QUOTED = {"quoted_only", "reported_event", "rejected_by_author"}
RANK = {"NO_ALERT": 0, "CONTEXT_REVIEW": 1, "ALERT": 2}


class Thresholds(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    risk: int = Field(gt=0, le=100)
    confidence: int = Field(gt=0, le=100)
    coverage: int = Field(gt=0, le=100)
    without_quote: int = Field(gt=0, le=100)

    @model_validator(mode="after")
    def validate_exception(self):
        if self.without_quote < self.confidence:
            raise ValueError("Ngưỡng thiếu trích dẫn phải cao hơn hoặc bằng ngưỡng tin cậy.")
        return self


def validate(config):
    Thresholds.model_validate(config["thresholds"])
    rules = config["rules"]
    if not (EDITORIAL | VERIFY | {"ordinary", "ambiguous", "violence", "other_review"}) <= rules.keys():
        raise ValueError("Thiếu nhóm tiêu chí.")
    for code, (score, name, refs) in rules.items():
        if type(score) is not int or not 0 <= score <= 100 or not name or not isinstance(refs, list):
            raise ValueError("Tiêu chí không hợp lệ.")
        if (score == 0) != (code == "ordinary"):
            raise ValueError("Chỉ tiêu chí thông thường được nhận điểm cơ sở bằng 0.")
    weights = config["coverage_weights"]
    if set(weights) != {"text", "image", "recording", "comments"} or any(
        type(v) is not int or v <= 0 for v in weights.values()
    ):
        raise ValueError("Trọng số độ đầy đủ không hợp lệ.")
    comments = config["comments"]
    if not (
        0 <= config["independent_bonus"] <= 10
        and comments["minimum"] >= 1
        and 0 < comments["medium_ratio"] < comments["high_ratio"] <= 100
        and 0 <= comments["medium_bonus"] <= comments["high_bonus"] <= 5
    ):
        raise ValueError("Cấu hình cộng điểm không hợp lệ.")


def coverage(context, tones, weights):
    rows = context.get("segments", [])
    sent = sum(len(row["text"]) for row in rows)
    ratio = min(1, sent / max(1, context.get("source_characters", sent)))
    parts = {}
    if any(row["source_id"].startswith(("title", "post", "comment:")) for row in rows):
        parts["text"] = ratio
    if context.get("image_count"):
        images = {row["source_id"].split(":")[1] for row in rows if row["source_id"].startswith("ocr:")}
        read = len(images) + context.get("empty_ocr_count", 0)
        parts["image"] = min(1, read / context["image_count"])
    media = context.get("media_coverage") or {}
    if media.get("total"):
        ids = {
            row["location"]["media_id"] for row in rows
            if row["source_id"].startswith(("transcript:", "frame_ocr:")) and row.get("location")
        }
        parts["recording"] = min(1, len(ids) / media["total"])
    if tones.get("text_comments"):
        parts["comments"] = tones["analyzed"] / tones["text_comments"]
    total = sum(weights[key] for key in parts)
    score = round(100 * sum(weights[k] * v for k, v in parts.items()) / total) if total else 0
    return score, {key: round(value * 100) for key, value in parts.items()}


def normalized(text):
    text = unicodedata.normalize("NFC", text).casefold()
    return " ".join(re.findall(r"\w+", text))


def comment_bonus(tones, index, rules):
    # Chỉ tính một lần cho mỗi văn bản khác nhau, kể cả khi có nhiều bản sao.
    total = tones.get("unique_count", 0)
    if total < rules["minimum"]:
        return 0
    aligned = tones["aligned_counts"].get(str(index), 0)
    ratio = aligned * 100 / total
    for level in ("high", "medium"):
        if ratio >= rules[level + "_ratio"]:
            return rules[level + "_bonus"]
    return 0


def input_issue(value, context):
    """Thiếu đầu vào khác với việc có một phát hiện đang chờ kiểm chứng."""
    if context.get("preflight_reason"):
        return "Chưa có đủ văn bản nguồn, chữ trong ảnh hoặc lời phiên âm để phân tích."
    if context.get("truncated"):
        return "Nội dung gửi phân tích đã bị cắt. Cần xem phần còn thiếu."
    if value["title_analysis"]["body_support"] == "not_demonstrated_in_body":
        return "Phần thân chưa thể hiện nhận định ở tiêu đề."
    if value.get("missing_context"):
        return "Còn thiếu ngữ cảnh quan trọng để hiểu nội dung bài."
    return None


def assess(item, target, value, context, policy, quality):
    code = item["rule"]
    base, label, refs = policy["rules"][code]
    limit = policy["thresholds"]
    voice = item["voice"]
    local = item["scope"] == "in_scope" and value["scope"] == "in_scope"
    matched = bool(item.get("proof"))
    structural_score = (
        (30 if matched else 0)
        + (25 if voice != "unclear" else 0)
        + (25 if local and target["code"] != "T0" else 0)
        + round(item["confidence"] / 5)
    )
    confidence = min(structural_score, item["confidence"])
    score = {
        "base": base, "confidence": confidence, "label": label, "references": refs,
        "basis": "editorial" if code in EDITORIAL else "reference" if refs else "context",
        "matched": matched, "exception": False, "independent_bonus": 0, "comment_bonus": 0,
    }

    def finish(decision, reason):
        if decision == "NO_ALERT":
            score["base"] = 0
        return {**score, "decision": decision, "reason": reason}

    if "out_of_scope" in (item["scope"], value["scope"]):
        return finish("NO_ALERT", "Ngoài phạm vi Việt Nam.")
    if voice in QUOTED:
        return finish("NO_ALERT", "Chỉ trích dẫn, đưa tin hoặc phản bác.")
    if code == "ordinary" or item["label"] == "C8":
        return finish("NO_ALERT", "Nhắc tên, góp ý hoặc kiến nghị ôn hòa.")
    if not local or voice == "unclear" or target["code"] == "T0":
        return finish("CONTEXT_REVIEW", "Chưa rõ phạm vi, đối tượng hoặc người phát ngôn.")
    if code in EDITORIAL:
        expected = {"T5"} if code == "leader_criticism" else {"T2", "T3"}
        if target["code"] not in expected or target["sentiment"] not in {"negative", "mixed"}:
            return finish("CONTEXT_REVIEW", "Chưa xác định lời phê bình hướng trực tiếp đến đối tượng.")
    if code == "impersonation":
        return finish("CONTEXT_REVIEW", "Cần người kiểm tra tệp gốc và xác minh nghi vấn giả mạo.")
    if code in VERIFY or item["label"] == "C5":
        return finish("CONTEXT_REVIEW", "Cần nguồn độc lập để kiểm chứng nhận định này.")
    if (item["label"] == "C9") != (code == "violence"):
        return finish("CONTEXT_REVIEW", "Phân loại hành vi chưa nhất quán.")
    if item["source_field"] == "title" and value["title_analysis"]["body_support"] in {
        "not_demonstrated_in_body", "unclear", "partially_supported"
    }:
        return finish("CONTEXT_REVIEW", "Phần thân chưa làm rõ nhận định ở tiêu đề.")
    incomplete = context.get("truncated") or item["missing_context"] or value.get("missing_context")
    if incomplete or quality < limit["coverage"]:
        return finish("CONTEXT_REVIEW", "Chưa đủ nội dung để kết luận.")
    if base < limit["risk"]:
        return finish("CONTEXT_REVIEW", "Dấu hiệu chưa đạt ngưỡng cảnh báo.")
    if not matched and item["confidence"] >= limit["without_quote"]:
        score["exception"] = True
    elif not matched or confidence < limit["confidence"]:
        return finish("CONTEXT_REVIEW", "Thiếu trích dẫn hoặc độ tin cậy chưa đạt ngưỡng.")
    return finish("ALERT", label + (" · Chưa khớp nguyên văn." if not matched else "."))


def apply(value, context, plan):
    policy = plan["rules"]["scoring"]
    tones = value.get("comment_sentiment") or {}
    quality, parts = coverage(context, tones, policy["coverage_weights"])
    targets = {row["name_as_written"]: row for row in value["targets"]}
    findings = value["findings"]
    for item in findings:
        item["score"] = assess(item, targets[item["target"]], value, context, policy, quality)
    for index, item in enumerate(findings, 1):
        score = item["score"]
        # Hai nhãn trên cùng bằng chứng hoặc bản lặp caption/OCR không tạo điểm mới.
        if score["decision"] == "ALERT" and score["matched"]:
            if any(
                other["incident"] == item["incident"]
                and other["rule"] != item["rule"]
                and other["score"]["decision"] == "ALERT"
                and other["score"]["matched"]
                and normalized(other["evidence"]) != normalized(item["evidence"])
                for other in findings
            ):
                score["independent_bonus"] = policy["independent_bonus"]
            if item["invites_reactions"]:
                score["comment_bonus"] = comment_bonus(tones, index, policy["comments"])
        score["risk"] = min(100, score["base"] + score["independent_bonus"] + score["comment_bonus"])

    # Không lấy độ tin cậy của một câu để nâng điểm cho câu khác.
    winner = max(
        range(len(findings)),
        key=lambda i: (
            RANK[findings[i]["score"]["decision"]],
            findings[i]["score"]["risk"],
            findings[i]["score"]["confidence"],
        ),
        default=None,
    )
    score = findings[winner]["score"] if winner is not None else {}
    decision = score.get("decision", "NO_ALERT")
    reason = score.get("reason", "Không có phát hiện thuộc tiêu chí cảnh báo.")
    risk = score.get("risk", 0)
    confidence = score.get("confidence", value["confidence"])
    if value["scope"] == "out_of_scope":
        reason = "Ngoài phạm vi Việt Nam."
    elif decision == "NO_ALERT":
        # Không lấy độ tin cậy thấp của toàn bài làm dấu hiệu rủi ro.
        issue = input_issue(value, context)
        if issue:
            decision, reason = "INSUFFICIENT_DATA", issue
            risk = None
            confidence = value["confidence"]
            winner = None
        elif value["confidence"] < policy["thresholds"]["confidence"]:
            reason += " Độ tin cậy chung thấp, chưa có dấu hiệu cụ thể cần kiểm chứng."
    value["scoring"] = {
        "law_id": policy["law_id"],
        "rules_sha256": plan["rules_sha256"], "thresholds": policy["thresholds"],
        "risk": risk, "confidence": confidence, "coverage": quality, "components": parts,
        "finding": winner + 1 if winner is not None else None,
        "exception": score.get("exception", False),
    }
    priority = "P3" if decision == "CONTEXT_REVIEW" else "NONE"
    if decision == "ALERT":
        priority = "P1" if score["base"] >= 90 else "P2" if risk >= 80 else "P3"
    value["alert"] = {
        "decision": decision, "reason": reason, "priority": priority,
        "certainty": "high" if confidence >= policy["thresholds"]["confidence"] else (
            "medium" if confidence >= 65 else "low"
        ),
        "negative_content_origin": list(dict.fromkeys(row["voice"] for row in findings)),
    }
    # Trạng thái đầu vào không phải một trong ba mức đánh giá nội dung.
    value["suggested_label"] = (
        "insufficient_data" if decision == "INSUFFICIENT_DATA"
        else plan["rules"]["label_to_suggested"][decision]
    )
    return value
