"""从标准属性和 OSM 标签提取共用的业务字段。"""

import math


TEXT_FIELDS = {
    "admin": {
        "admin_code": ("admin_code_cn", "admin_code"),
        "admin_level": ("level", "admin_level"),
        "parent_code": ("parent_code",),
        "country_code": ("country_code",),
        "representation": ("representation",),
    },
    "building": {
        "building_type": ("building_type", "building"),
        "building_use": ("building_use", "building:use"),
        "material": ("material", "building:material"),
        "address": ("address", "addr:full"),
    },
    "road": {
        "road_class": ("road_class", "highway"),
        "route_ref": ("route_ref", "ref"),
        "surface": ("surface",),
        "oneway": ("oneway",),
        "maxspeed": ("maxspeed",),
        "bridge": ("bridge",),
        "tunnel": ("tunnel",),
    },
    "railway": {
        "railway_type": ("railway_type", "railway"),
        "route_ref": ("route_ref", "ref"),
        "gauge": ("gauge",),
        "electrified": ("electrified",),
        "operator": ("operator",),
    },
    "water": {
        "water_type": ("water_type", "water", "waterway", "natural"),
        "intermittent": ("intermittent",),
    },
    "landuse": {
        "landuse_type": ("landuse_type", "landuse"),
        "surface": ("surface",),
        "operator": ("operator",),
    },
    "place": {
        "place_type": ("place_type", "place", "natural"),
        "aliases": ("aliases", "alt_name"),
        "capital": ("capital",),
    },
    "poi": {
        "category": ("category", "amenity", "shop", "tourism", "leisure", "office", "healthcare", "craft"),
        "category_code": ("category_code", "typecode"),
        "address": ("address", "addr:full"),
        "operator": ("operator",),
        "opening_hours": ("opening_hours",),
    },
}
NUMBER_FIELDS = {
    "building": {"height_m": ("height_m", "height"), "levels": ("levels", "building:levels")},
    "road": {"lanes": ("lanes",), "width_m": ("width_m", "width")},
    "railway": {"tracks": ("tracks",)},
    "water": {"width_m": ("width_m", "width")},
    "place": {"population": ("population",)},
}


def _value(properties, tags, names):
    """优先读取统一字段，再读取原始标签。"""
    for name in names:
        for fields in (properties, tags):
            value = fields.get(name)
            if isinstance(value, (str, int, float)) and not isinstance(value, bool) and str(value).strip():
                return str(value).strip()
    return None


def _number(value, metres):
    """读取数值，米制字段也接受以 m 或米标注的值。"""
    if value is None:
        return None
    if metres:
        value = value.removesuffix("m").removesuffix("米").strip()
    try:
        number = float(value)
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
        fields[key] = _number(_value(properties, tags, aliases), metres=key.endswith("_m"))
    return fields
