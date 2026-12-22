"""Đối chiếu tham chiếu nguồn và tính cảnh báo nội dung; không chấm điểm tài khoản."""

from . import comment_sentiment, responses, scoring
from .editorial_inputs import source_field
from .media_evidence import locate


def fail(message, code="response_schema"):
    from .client import AIError

    raise AIError(message + " Chưa lưu kết quả.", code)


def resolve(reference, sources, quotes, *, kb=False):
    """Chỉ lấy văn bản và vị trí từ nguồn đã gửi. Model cung cấp hai mã tham chiếu."""
    if reference is None:
        return None
    source_id = reference["source_id"]
    if source_id.startswith("kb:") != kb:
        fail("Loại nguồn trích dẫn không đúng vai trò.", "evidence_source")
    quote = quotes.get(reference["quote_id"])
    if not quote or quote["source_id"] != source_id:
        fail("Bằng chứng chọn mã đoạn hoặc nguồn không khớp.", "evidence_reference")
    try:
        media = locate(sources[source_id], quote["quote"])
    except (ValueError, TypeError, KeyError):
        fail("Vị trí bằng chứng media không hợp lệ.", "evidence_location")
    if media is None:
        return dict(quote)
    return {**quote, "media": media.model_dump(exclude_none=True)}


def checked(parsed, segments, context, plan, catalog):
    value, rules = parsed.model_dump(), plan["rules"]
    if value["post_id"] != context.get("post_id"):
        fail("AI trả post_id không khớp bài đang phân tích.")
    for item in [*value["limitations"], *value["reviewer_questions"]]:
        if not isinstance(item, str) or not 1 <= len(item) <= 1000:
            fail("Giới hạn hoặc câu hỏi người duyệt không hợp lệ.")
    sources = {item["source_id"]: item for item in segments}
    quotes = {item["quote_id"]: item for item in catalog}
    evidence = []

    def proof(reference, kb=False):
        result = resolve(reference, sources, quotes, kb=kb)
        if result:
            evidence.append(result)
        return result

    targets = {}
    for target in value["targets"]:
        checked_proof = proof(target["evidence"])
        if responses.source_quote(target["name_as_written"], checked_proof["quote"]) is None:
            fail("Tên đối tượng không xuất hiện nguyên văn trong bằng chứng.", "evidence_reference")
        if target["name_as_written"] in targets:
            fail("AI trả nhiều đối tượng cùng tên, cần làm rõ ngữ cảnh.")
        target.update(
            evidence=checked_proof["quote"],
            source_id=checked_proof["source_id"],
            proof=checked_proof,
        )
        targets[target["name_as_written"]] = target
    title = value["title_analysis"]
    expected = context.get("title_context", {"title_text": None, "title_origin": "absent"})
    if (
        title["title_text"] != expected["title_text"]
        or title["title_origin"] != expected["title_origin"]
    ):
        fail("AI tự tạo hoặc sửa tiêu đề so với đầu vào.")
    title["evidence"] = proof(title["evidence"])
    title["body_evidence"] = [proof(ref) for ref in title["body_evidence"]]
    if expected["title_origin"] == "absent":
        if title["evidence"] or title["body_support"] != "not_applicable":
            fail("Bài không có tiêu đề nhưng AI tự đánh giá bằng chứng tiêu đề.")
    elif not title["evidence"] or title["evidence"]["source_id"] != "title":
        fail("Tiêu đề cần bằng chứng từ nguồn title.", "evidence_reference")
    if any(source_field(item["source_id"]) != "text" for item in title["body_evidence"]):
        fail(
            "Căn cứ phần thân phải trích từ phần thân, không từ tiêu đề hay KB.",
            "evidence_reference",
        )
    if (
        title["body_support"] in {"supported_in_body", "partially_supported"}
        and not title["body_evidence"]
    ):
        fail("Nhận định phần thân có căn cứ nhưng thiếu trích dẫn phần thân.", "evidence_reference")
    limitations = []
    if context.get("truncated"):
        limitations.append("Đầu vào đã bị cắt. Kết quả chỉ áp dụng cho phần nội dung được gửi.")
        if title["body_support"] == "not_demonstrated_in_body":
            title["body_support"] = "unclear"
            title["explanation"] = (
                "Đầu vào đã bị cắt; chưa thể đánh giá đầy đủ căn cứ trong phần thân."
            )
    shared = (context.get("post_context") or {}).get("is_shared")
    if shared:
        limitations.append("Chưa tách chắc chắn lời dẫn của người chia sẻ và nội dung bài gốc.")
    for finding in value["findings"]:
        if finding["target"] not in targets:
            fail("Phát hiện tham chiếu đối tượng không tồn tại.", "evidence_reference")
        checked_proof = proof(finding["evidence"])
        if checked_proof and source_field(checked_proof["source_id"]) != finding["source_field"]:
            fail("Phát hiện gán sai loại nguồn bằng chứng.", "evidence_source")
        if (
            shared
            and finding["voice"] == "author_endorsed"
            and finding["source_field"] != "author_comment_on_share"
        ):
            finding["voice"] = "unclear"
        finding.update(
            evidence=checked_proof["quote"] if checked_proof else None,
            source_id=checked_proof["source_id"] if checked_proof else None,
            proof=checked_proof,
        )
    references = {
        item["source_id"]: item for item in context.get("kb_snapshot", {}).get("items", [])
    }
    claims = []
    for item in value["claims_to_verify"]:
        checked_proof = proof(item["evidence"])
        verified = []
        for reference in item["sources_checked"]:
            source = proof(reference, kb=True)
            metadata = references.get(source["source_id"])
            if not metadata or not metadata.get("approval_id"):
                fail(
                    "Nguồn kiểm chứng chưa được nhập, duyệt và gửi cho model.", "evidence_reference"
                )
            verified.append(
                {
                    **source,
                    **{
                        key: metadata.get(key)
                        for key in (
                            "title",
                            "source_url",
                            "revision",
                            "content_sha256",
                            "approval_id",
                            "approved_by",
                        )
                    },
                }
            )
        if item["status"] in {"supported", "contradicted"} and not verified:
            fail(
                "AI xác nhận hỗ trợ/bác bỏ nhưng chưa trích nguồn đối chiếu đã đọc.",
                "evidence_reference",
            )
        item.update(
            evidence=checked_proof["quote"],
            source_id=checked_proof["source_id"],
            proof=checked_proof,
            sources_checked=verified,
        )
        claims.append(
            {
                **checked_proof,
                "statement": item["claim"],
                "claim_type": item["kind"],
                "verification_status": item["status"],
                "sources_checked": verified,
            }
        )
    tones = value.pop("comment_tones")
    if "comment_sentiment_input" in context:
        value["comment_sentiment"] = comment_sentiment.summarize(
            context["comment_sentiment_input"], tones, value["findings"]
        )
    scoring.apply(value, context, plan)
    alert = value["alert"]
    if any(row.get("location") for row in segments):
        limitations.append(
            "Ảnh/video được đọc qua OCR hoặc phiên âm; chưa xác nhận danh tính hay toàn bộ cảnh quay."
        )
    if context.get("media_coverage", {}).get("without_text"):
        limitations.insert(
            0,
            "Còn video/âm thanh chưa có văn bản; nhận định chỉ dựa trên caption và phần nguồn đã trích xuất được.",
        )
    value["limitations"] = list(dict.fromkeys([*limitations, *value["limitations"]]))[
        : rules["max_limitations"]
    ]
    flat, seen = [], set()
    for item in evidence:
        key = (item["source_id"], item["quote"])
        if key not in seen:
            seen.add(key)
            flat.append(item)
    return {
        **value,
        "analysis_version": plan["protocol"],
        "intent": "other",
        "topics": ["public_policy" if value["scope"] == "in_scope" else "other"],
        "suggested_label": rules["label_to_suggested"][alert["decision"]],
        "reason": value["summary"] + "\n" + alert["reason"],
        "claims": claims,
        "evidence": flat,
        "missing_information": value["reviewer_questions"],
        "priority_policy": {
            "version": value["scoring"]["version"],
            "rules_sha256": plan["rules_sha256"],
            "model_proposal": None,
            "computed_by": "backend",
        },
    }
