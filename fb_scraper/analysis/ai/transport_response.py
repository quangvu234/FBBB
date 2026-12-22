"""Decode JSON or a completed OpenAI-compatible SSE stream without another call."""

import json


def decode(raw, content_type, name):
    from .client import AIError

    try:
        value = json.loads(raw)
    except (UnicodeError, ValueError):
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeError:
            raise AIError(f"{name} trả dữ liệu không đọc được.", "response_envelope") from None
        stream = isinstance(content_type, str) and "text/event-stream" in content_type.lower()
        looks_stream = text.lstrip().startswith(("data:", "event:", ":", "id:", "retry:"))
        if (text.strip() and not looks_stream) or (not stream and not looks_stream):
            raise AIError(
                f"{name} trả dữ liệu không phải JSON hoặc SSE. Kiểm tra Base URL và gateway.",
                "response_envelope",
            ) from None
        return _stream(text, name)
    if not isinstance(value, dict):
        raise AIError(f"{name} trả dữ liệu không hợp lệ.", "response_envelope")
    return value


def _stream(text, name):
    from .client import AIError

    events, lines = [], []
    for line in text.splitlines() + [""]:
        if not line:
            if lines:
                events.append("\n".join(lines))
                lines = []
        elif line.startswith("data:"):
            value = line[5:]
            lines.append(value[1:] if value.startswith(" ") else value)
    parts, refusals, model, identity, usage, finish = [], [], None, None, None, None
    done, found = False, False
    try:
        for event in events:
            if event == "[DONE]":
                done = True
                continue
            if done:
                raise ValueError()
            item = json.loads(event)
            if not isinstance(item, dict):
                raise ValueError()
            if item.get("error"):
                raise AIError(
                    f"{name} báo lỗi trong luồng phản hồi; chưa lưu kết quả.", "response_incomplete"
                )
            if item.get("model"):
                if not isinstance(item["model"], str) or (model and model != item["model"]):
                    raise ValueError()
                model = item["model"]
            if item.get("id"):
                if identity and identity != item["id"]:
                    raise ValueError()
                identity = item["id"]
            if item.get("usage") is not None:
                if not isinstance(item["usage"], dict):
                    raise ValueError()
                usage = item["usage"]
            choices = item.get("choices", [])
            if not isinstance(choices, list):
                raise ValueError()
            for choice in choices:
                if not isinstance(choice, dict):
                    raise ValueError()
                if choice.get("index", 0) != 0:
                    continue
                found = True
                delta = choice.get("delta", choice.get("message", {}))
                if not isinstance(delta, dict):
                    raise ValueError()
                content = delta.get("content")
                if content is not None:
                    if not isinstance(content, str) or finish is not None:
                        raise ValueError()
                    parts.append(content)
                refusal = delta.get("refusal")
                if refusal:
                    if not isinstance(refusal, str):
                        raise ValueError()
                    refusals.append(refusal)
                if choice.get("finish_reason") is not None:
                    if finish is not None or not isinstance(choice["finish_reason"], str):
                        raise ValueError()
                    finish = choice["finish_reason"]
        if not found or finish is None:
            raise AIError(
                f"{name} ngắt luồng trước khi hoàn tất; chưa lưu kết quả. Không tự gửi lại.",
                "response_incomplete",
            )
        if not parts and not refusals:
            raise AIError(
                f"{name} trả luồng không có nội dung; chưa lưu kết quả.", "response_incomplete"
            )
        result = {
            "choices": [
                {
                    "index": 0,
                    "finish_reason": finish,
                    "message": {"role": "assistant", "content": "".join(parts)},
                }
            ]
        }
        if refusals:
            result["choices"][0]["message"]["refusal"] = "".join(refusals)
        if model:
            result["model"] = model
        if identity:
            result["id"] = identity
        if usage is not None:
            result["usage"] = usage
        return result
    except AIError:
        raise
    except (ValueError, TypeError, KeyError):
        raise AIError(
            f"{name} trả luồng SSE không hợp lệ; chưa lưu kết quả.", "response_envelope"
        ) from None
