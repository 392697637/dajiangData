"""字段名规整、类型推断与属性文本裁剪。"""

from datetime import date, datetime


# DBF 字段名最长 10 字符且不能以数字开头；非 ASCII 名统一回退为位置编号。
def safe_field_names(keys):
    used = set()
    mapping = {}
    for index, key in enumerate(keys, 1):
        raw = str(key).strip()
        name = "".join(ch for ch in raw.upper() if ch.isascii() and (ch.isalnum() or ch == "_"))
        if not name:
            name = f"F{index}"
        name = name[:10]
        if name[0].isdigit():
            name = f"F{name}"[:10]
        candidate = name
        seq = 2
        while candidate in used:
            suffix = str(seq)
            candidate = f"{name[:10 - len(suffix)]}{suffix}"
            seq += 1
        used.add(candidate)
        mapping[key] = candidate
    return mapping


# 按非空值推断 DBF 字段类型：整数、浮点或文本。
def infer_field(values, max_text_bytes=254, encoding="utf-8"):
    present = [value for value in values if value is not None and value != ""]
    if not present:
        return {"type": "C", "size": 1, "decimal": 0}

    if all(isinstance(value, bool) for value in present):
        return {"type": "C", "size": 1, "decimal": 0}
    if all(isinstance(value, int) and not isinstance(value, bool) for value in present):
        return {"type": "N", "size": 18, "decimal": 0}
    if all(isinstance(value, (int, float)) and not isinstance(value, bool) for value in present):
        return {"type": "N", "size": 18, "decimal": 6}

    longest = max(_text_length(value, encoding) for value in present)
    return {"type": "C", "size": min(max(longest, 1), max_text_bytes), "decimal": 0}


# 按字节裁剪文本，遇到多字节字符边界时丢弃残缺字节，避免半个汉字。
def truncate_text(value, max_bytes, encoding="utf-8"):
    text = _as_text(value)
    raw = text.encode(encoding, errors="replace")
    if len(raw) <= max_bytes:
        return text
    return raw[:max_bytes].decode(encoding, errors="ignore")


# 按字段定义把 Python 值转换成可写入 DBF 的值。
def format_value(value, field, max_text_bytes=254, encoding="utf-8"):
    if value is None or value == "":
        return 0 if field["type"] == "N" else ""
    if field["type"] == "N":
        if isinstance(value, bool):
            return int(value)
        if isinstance(value, (int, float)):
            return value
        try:
            return float(str(value))
        except (TypeError, ValueError):
            return 0
    if isinstance(value, bool):
        return "Y" if value else "N"
    return truncate_text(value, min(field["size"], max_text_bytes), encoding)


# 从一组要素的属性中收集统一字段清单及其 DBF 定义。
def collect_fields(rows, max_text_bytes=254, encoding="utf-8"):
    from collections import OrderedDict

    keys = list(OrderedDict.fromkeys(key for _, props in rows for key in props))
    fields = {
        key: infer_field([props.get(key) for _, props in rows],
                         max_text_bytes=max_text_bytes, encoding=encoding)
        for key in keys
    }
    return fields, safe_field_names(keys)


def _text_length(value, encoding):
    return len(_as_text(value).encode(encoding, errors="replace"))


def _as_text(value):
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, (dict, list)):
        import json

        return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    return str(value)
