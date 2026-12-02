"""组织 OSM 图层规则和行政区划表定义。"""

from . import building, landuse, railway, road, water


GEOMETRY_TYPES_BY_LAYER = {
    "admin": ("point", "line", "polygon"),
    "building": building.GEOMETRY_TYPES,
    "road": road.GEOMETRY_TYPES,
    "railway": railway.GEOMETRY_TYPES,
    "water": water.GEOMETRY_TYPES,
    "landuse": landuse.GEOMETRY_TYPES,
}
