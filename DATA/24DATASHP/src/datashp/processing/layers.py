"""各数据来源共用的几何类别、类型集合和 Shapefile 形状类型。"""

import shapefile


GEOMETRIES = ("point", "line", "polygon")
CATEGORIES = GEOMETRIES  # 兼容旧调用名称

_POINT_TYPES = ("Point", "MultiPoint")
_LINE_TYPES = ("LineString", "MultiLineString")
_POLY_TYPES = ("Polygon", "MultiPolygon")
GEOMETRY_TYPES = _POINT_TYPES + _LINE_TYPES + _POLY_TYPES

SHAPE_TYPES = {"point": shapefile.POINT, "line": shapefile.POLYLINE, "polygon": shapefile.POLYGON}
LAYER_GEOMETRIES = {"point": _POINT_TYPES, "line": _LINE_TYPES, "polygon": _POLY_TYPES}


# 把几何映射到输出类别；null 几何返回 None。
def categorize(geometry):
    if not geometry:
        return None
    kind = geometry.get("type")
    if kind in _POINT_TYPES:
        return "point"
    if kind in _LINE_TYPES:
        return "line"
    if kind in _POLY_TYPES:
        return "polygon"
    return None
