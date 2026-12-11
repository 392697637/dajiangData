"""按数据类型将 POI86 属性转换为 DATAGEO 字段。"""

from . import admin, building, landuse, place, poi, railway, road, water


_FIELDS_BY_LAYER = {
    "admin": admin.FIELDS,
    "building": building.FIELDS,
    "water": water.FIELDS,
    "place": place.FIELDS,
    "poi": poi.FIELDS,
    "road": road.FIELDS,
    "railway": railway.FIELDS,
    "landuse": landuse.FIELDS,
}
_NAME_FIELDS = ("name", "中文名称", "名称", "NAME")
_ADMIN_LEVELS_CN = {"国家": "country", "省": "province", "省级": "province",
                    "市": "city", "地市级": "city", "区县": "county", "县级": "county",
                    "乡镇": "township", "乡镇级": "township", "村": "village", "村级": "village"}


def map_layer(layer, properties):
    """保留原字段，并填充已识别的统一字段。"""
    mappings = {"name": _NAME_FIELDS, **_FIELDS_BY_LAYER[layer]}
    mapped = {}
    for key, aliases in mappings.items():
        for alias in aliases:
            value = properties.get(alias)
            if isinstance(value, (str, int, float)) and not isinstance(value, bool) and str(value).strip():
                mapped[key] = value
                break
    if layer == "admin":
        if "level" in mapped:
            raw_level = str(mapped["level"]).strip()
            mapped["level"] = _ADMIN_LEVELS_CN.get(raw_level, raw_level)
        else:
            code = str(mapped.get("admin_code_cn", ""))
            if code == "100000":
                mapped["level"] = "country"
            elif len(code) == 6 and code.isascii() and code.isdigit():
                mapped["level"] = "province" if code.endswith("0000") else "city" if code.endswith("00") else "county"
        mapped.setdefault("country_code", properties.get("country_code") or "CN")
    return mapped
