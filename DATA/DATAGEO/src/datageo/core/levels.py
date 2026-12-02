"""根据 OSM 标签和国家映射识别行政级别，并保留原始值。"""

import json
import re


LEVEL_NAMES = {
    "country": "国家",
    "province": "省级",
    "city": "市级",
    "county": "县级",
    "township": "乡镇级",
    "village": "村级",
}

_BUILTIN_LEVELS = {
    "CN": {2: "country", 4: "province", 5: "city", 6: "county", 8: "township", 10: "village"}
}

PLACE_LEVELS = {
    "country": "country", "state": "province", "province": "province", "region": "province",
    "city": "city", "county": "county", "town": "township", "municipality": "township",
    "village": "village", "hamlet": "village",
}


# 使用固定格式的 ISO 代码和区域键，保证输出路径使用可移植的名称。
def region_key(value):
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", value):
        raise ValueError("区域 ID 须使用小写字母、数字、短横线或下划线")
    return value


# 行政边界数字级别来自 OSM 原始标签。
def raw_level(tags):
    value = tags.get("admin_level", "")
    return int(value) if re.fullmatch(r"[0-9]{1,2}", value) else None


# 优先用要素自身的 ISO 标签，并记录使用提取包级别的国家提示。
def find_country(tags, fallback=None):
    value = tags.get("ISO3166-1:alpha2") or tags.get("ISO3166-1")
    if not value:
        value = (tags.get("ISO3166-2") or "").split("-", 1)[0] or tags.get("addr:country")
    if value and re.fullmatch(r"[A-Za-z]{2}", value):
        return value.upper(), "osm_tag"
    if any(tags.get(key) for key in ("ref:admin:CN", "ref:admin:CN:mca", "ref:admin:CN:nbs")):
        return "CN", "osm_tag"
    return (fallback, "extract") if fallback else (None, None)


# 用用户提供的 JSON 增补国家映射，已内置的规则也可逐级覆盖。
def load_level_map(path=None):
    levels = {code: dict(rules) for code, rules in _BUILTIN_LEVELS.items()}
    if path is None:
        return levels
    supplied = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(supplied, dict):
        raise ValueError("级别映射应为以 ISO 国家代码为键的 JSON 对象")
    for code, mapping in supplied.items():
        if not re.fullmatch(r"[A-Za-z]{2}", code) or not isinstance(mapping, dict):
            raise ValueError(f"国家级别映射无效：{code}")
        for original, level in mapping.items():
            if not re.fullmatch(r"[0-9]{1,2}", original) or not isinstance(level, str) or level not in LEVEL_NAMES:
                raise ValueError(f"无效的行政级别映射：{code}/{original}")
            levels.setdefault(code.upper(), {})[int(original)] = level
    return levels


# 已知国家使用对应规则，全球通用的国家层为 2，其余保留来源级别。
def boundary_level(original, country, levels):
    if original is None:
        return "unclassified", "unclassified"
    mapped = levels.get(country, {}).get(original)
    if mapped:
        return mapped, "country_map"
    if original == 2:
        return "country", "admin_level"
    return f"admin_level_{original:02d}", "admin_level"
