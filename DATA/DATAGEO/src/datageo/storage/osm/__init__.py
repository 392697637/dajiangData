"""组织 OSM 图层规则和行政区划表定义。"""

from . import building, landuse, railway, road, water


GEOMETRIES = ("point", "line", "polygon")
TAG_RULES_BY_LAYER = {
    "building": building,
    "road": road,
    "railway": railway,
    "water": water,
    "landuse": landuse,
}
GEOMETRY_TYPES_BY_LAYER = {
    "admin": GEOMETRIES,
    **{layer: tuple(rules.TAG_KEYS) for layer, rules in TAG_RULES_BY_LAYER.items()},
}
LAYERS = tuple(GEOMETRY_TYPES_BY_LAYER)
