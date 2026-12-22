"""Cắt đầu/cuối thành hai nguồn liên tục, không nối giả một đoạn trích dẫn."""


def select(records, budget):
    output = []
    truncated = False
    for record in records:
        text = record["text"]
        if not text:
            continue
        if budget <= 0:
            truncated = True
            continue
        if len(text) <= budget:
            output.append(dict(record))
            budget -= len(text)
            continue
        truncated = True
        head = max(1, budget * 2 // 3)
        tail = budget - head
        output.append(
            {**record, "text": text[:head], "source_span": [0, head], "omitted_middle": True}
        )
        if tail:
            output.append(
                {
                    **record,
                    "source_id": record["source_id"] + ":tail",
                    "text": text[-tail:],
                    "original_source_id": record["source_id"],
                    "source_span": [len(text) - tail, len(text)],
                    "omitted_middle": True,
                }
            )
        budget = 0
    return output, truncated
