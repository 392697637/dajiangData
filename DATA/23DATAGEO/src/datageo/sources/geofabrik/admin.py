"""读取 OSM 行政区划的原始编码、级别和名称。"""

import re

from ...processing.levels import LEVEL_NAMES


def raw_level(tags):
    """读取 OSM 行政级别数字。"""
    value = tags.get("admin_level", "")
    return int(value) if re.fullmatch(r"[0-9]{1,2}", value) else None


def find_country(tags, fallback=None):
    """优先使用行政区自身的国家标记。"""
    value = tags.get("ISO3166-1:alpha2") or tags.get("ISO3166-1")
    if not value:
        value = (tags.get("ISO3166-2") or "").split("-", 1)[0] or tags.get("addr:country")
    if value and re.fullmatch(r"[A-Za-z]{2}", value):
        return value.upper(), "osm_tag"
    if any(tags.get(key) for key in ("ref:admin:CN", "ref:admin:CN:mca", "ref:admin:CN:nbs")):
        return "CN", "osm_tag"
    return (fallback, "extract") if fallback else (None, None)


# 以带对象类型前缀的 OSM ID 关联同一行政区导出的点、线和面。
def admin_feature(tags, osm_type, osm_id, geometry, representation, original, level, level_source, country):
    code, code_source = country
    return {
        "type": "Feature",
        "id": f"{osm_type}/{osm_id}",
        "geometry": geometry,
        "properties": {
            "name": tags.get("name"),
            "name_zh": tags.get("name:zh"),
            "name_en": tags.get("name:en"),
            "osm_id": osm_id,
            "osm_type": osm_type,
            "country_code": code,
            "country_code_source": code_source,
            "admin_level": original,
            "level": level,
            "level_name": LEVEL_NAMES.get(level),
            "level_source": level_source,
            "place": tags.get("place"),
            "admin_code_cn": tags.get("ref:admin:CN") or tags.get("ref:admin:CN:mca"),
            "representation": representation,
        },
    }
