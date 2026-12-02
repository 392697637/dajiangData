"""从标准属性和 OSM 标签提取共用的业务字段。"""

import math


TEXT_FIELDS = {
    "admin": {"admin_code": ("admin_code_cn", "admin_code"), "admin_level": ("level", "admin_level"),
              "parent_code": ("parent_code",), "country_code": ("country_code",)},
    "building": {"building_type": ("building_type", "building")},
    "water": {"water_type": ("water_type", "water", "waterway", "natural")},
    "place": {"place_type": ("place_type", "place", "natural"), "aliases": ("aliases", "alt_name")},
    "poi": {"category": ("category", "amenity", "shop", "tourism", "leisure", "office", "healthcare", "craft"),
            "address": ("address", "addr:full")},
    "road": {"road_class": ("road_class", "highway"), "route_ref": ("route_ref", "ref")},
    "railway": {"railway_type": ("railway_type", "railway"), "route_ref": ("route_ref", "ref")},
    "landuse": {"landuse_type": ("landuse_type", "landuse")},
}
NUMBER_FIELDS = {"building": {"height_m": ("height_m", "height"), "levels": ("levels", "building:levels")}}


def _value(properties, tags, names):
    """优先读取统一字段，再读取原始标签。"""
    for name in names:
        for fields in (properties, tags):
            value = fields.get(name)
            if isinstance(value, (str, int, float)) and not isinstance(value, bool) and str(value).strip():
                return str(value).strip()
    return None


def _number(value):
    """保留能确认为数字的属性。建筑高度允许省略单位或使用米。"""
    if value is None:
        return None
    try:
        number = float(value.removesuffix(" m"))
    except ValueError:
        return None
    return number if math.isfinite(number) else None


def normalized_fields(layer, properties):
    """提取名称和该图层的业务字段。原始属性由调用方保存。"""
    tags = properties.get("tags")
    if not isinstance(tags, dict):
        tags = {}
    fields = {"name": _value(properties, tags, ("name_zh", "name:zh", "name"))}
    for key, aliases in TEXT_FIELDS.get(layer, {}).items():
        fields[key] = _value(properties, tags, aliases)
    if layer == "water" and fields["water_type"] is None and tags.get("landuse") == "reservoir":
        fields["water_type"] = "reservoir"
    for key, aliases in NUMBER_FIELDS.get(layer, {}).items():
        fields[key] = _number(_value(properties, tags, aliases))
    return fields
