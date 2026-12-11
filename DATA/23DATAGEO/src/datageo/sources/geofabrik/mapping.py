"""组织 Geofabrik 输入使用的 OSM 标签规则。"""

from . import building, landuse, place, poi, railway, road, water


TAG_RULES_BY_LAYER = {
    "building": building,
    "road": road,
    "railway": railway,
    "water": water,
    "landuse": landuse,
    "place": place,
    "poi": poi,
}
