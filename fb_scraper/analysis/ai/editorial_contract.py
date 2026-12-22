"""Hợp đồng cảnh báo nội dung; tiêu chí/prompt được đóng băng trong từng lượt."""

import hashlib
import json
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, create_model

from fb_scraper.common.paths import PROJECT_ROOT

from . import scoring

PROMPT_VERSION = "editorial-alert-v1"
FILES = ("editorial_rules.json", "editorial_system_prompt.txt", "editorial_post_prompt.txt")


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Reference(Strict):
    source_id: str = Field(min_length=1, max_length=100)
    quote_id: str = Field(min_length=1, max_length=100)


def load():
    try:
        raw = [(PROJECT_ROOT / "config" / name).read_text(encoding="utf-8-sig") for name in FILES]
        rules = json.loads(raw[0])
        scoring.validate(rules["scoring"])
        expected = {
            "targets": {"T" + str(i) for i in range(7)},
            "labels": {"C" + str(i) for i in range(1, 11)},
            "decisions": {"ALERT", "CONTEXT_REVIEW", "NO_ALERT"},
            "priorities": {"P1", "P2", "P3", "NONE"},
        }
        if any(set(rules[key]) != value for key, value in expected.items()):
            raise ValueError()
        if set(rules["label_to_suggested"]) != expected["decisions"] or set(
            rules["label_to_suggested"].values()
        ) != {"needs_verification", "insufficient_data", "no_claims"}:
            raise ValueError()
        for name in (
            "summary_max_characters",
            "reason_max_characters",
            "max_targets",
            "max_findings",
            "max_claims",
            "max_limitations",
            "max_questions",
        ):
            if type(rules[name]) is not int or not 1 <= rules[name] <= 4000:
                raise ValueError()
        if any(not value.strip() for value in raw[1:]):
            raise ValueError()
        model(rules)
    except (OSError, ValueError, KeyError, TypeError):
        raise ValueError(
            "Thiếu hoặc sai bộ tiêu chí editorial trong config/. Chưa gọi AI."
        ) from None
    return {
        "protocol": PROMPT_VERSION,
        "rules": rules,
        "system_prompt": raw[1],
        "post_prompt": raw[2],
        "rules_sha256": hashlib.sha256(raw[0].encode()).hexdigest(),
        "temperature": 0,
        "max_tokens": 6500,
        "max_requests": 1,
        "evidence_validator": "media-registry-v1",
    }


def model(rules):
    enum = lambda name: Literal[tuple(rules[name])]
    bounded = lambda maximum: Field(min_length=1, max_length=maximum)
    target = create_model(
        "EditorialTarget",
        __base__=Strict,
        code=(enum("targets"), ...),
        name_as_written=(
            str,
            Field(
                min_length=1,
                max_length=300,
                description="Chép một chuỗi con nguyên văn từ câu có quote_id được chọn trong evidence của chính đối tượng này; "
                "không đổi cách viết, không thêm tên hoặc chức vụ từ trí nhớ.",
            ),
        ),
        sentiment=(enum("sentiments"), ...),
        evidence=(Reference, ...),
    )
    tone = create_model(
        "CommentTone",
        __base__=Strict,
        id=(str, Field(pattern=r"^c[1-9][0-9]*$")),
        sentiment=(Literal["positive", "negative", "neutral", "unclear"], ...),
        aligned_with=(int | None, Field(ge=1, le=rules["max_findings"])),
        threat=(bool, ...),
    )
    finding = create_model(
        "EditorialFinding",
        __base__=Strict,
        label=(enum("labels"), ...),
        target=(
            str,
            Field(
                min_length=1,
                max_length=300,
                description="Chép chính xác targets[i].name_as_written của đối tượng đã khai báo. Không dùng mã T0–T6 hoặc tên khác.",
            ),
        ),
        evidence=(Reference | None, ...),
        rule=(Literal[tuple(rules["scoring"]["rules"])], ...),
        scope=(enum("scope"), ...),
        incident=(int, Field(ge=1, le=rules["max_findings"])),
        confidence=(int, Field(ge=0, le=100)),
        missing_context=(bool, ...),
        invites_reactions=(bool, ...),
        source_field=(enum("source_fields"), ...),
        voice=(enum("voices"), ...),
        reason=(str, bounded(rules["reason_max_characters"])),
    )
    claim = create_model(
        "EditorialClaim",
        __base__=Strict,
        claim=(str, bounded(1000)),
        kind=(enum("claim_kinds"), ...),
        status=(enum("claim_status"), ...),
        evidence=(Reference, ...),
        sources_checked=(list[Reference], Field(max_length=5)),
        verification_needed=(str, Field(max_length=1000)),
    )
    title = create_model(
        "EditorialTitle",
        __base__=Strict,
        title_text=(str | None, Field(max_length=1000)),
        title_origin=(enum("title_origin"), ...),
        sentiment=(enum("sentiments"), ...),
        body_support=(enum("body_support"), ...),
        explanation=(str, Field(max_length=rules["reason_max_characters"])),
        evidence=(Reference | None, ...),
        body_evidence=(list[Reference], Field(max_length=5)),
    )
    return create_model(
        "EditorialResult",
        __base__=Strict,
        post_id=(int | None, ...),
        summary=(str, bounded(rules["summary_max_characters"])),
        confidence=(int, Field(ge=0, le=100)),
        scope=(enum("scope"), ...),
        missing_context=(bool, ...),
        # summarize() đối chiếu số lượng và ID với đúng danh sách bình luận đã gửi.
        comment_tones=(list[tone], ...),
        title_analysis=(title, ...),
        targets=(list[target], Field(max_length=rules["max_targets"])),
        findings=(list[finding], Field(max_length=rules["max_findings"])),
        claims_to_verify=(list[claim], Field(max_length=rules["max_claims"])),
        limitations=(list[str], Field(max_length=rules["max_limitations"])),
        reviewer_questions=(list[str], Field(max_length=rules["max_questions"])),
    )


def response_format(plan):
    schema = model(plan["rules"]).model_json_schema()
    return {
        "type": "json_schema",
        "json_schema": {"name": "editorial_alert", "strict": True, "schema": schema},
    }
