"""按地理图层组织 PostGIS 存储规则和表定义。"""

from . import admin, building, landuse, railway, road, water


GEOMETRY_TYPES_BY_LAYER = {
    "admin": admin.GEOMETRY_TYPES,
    "building": building.GEOMETRY_TYPES,
    "road": road.GEOMETRY_TYPES,
    "railway": railway.GEOMETRY_TYPES,
    "water": water.GEOMETRY_TYPES,
    "landuse": landuse.GEOMETRY_TYPES,
}
