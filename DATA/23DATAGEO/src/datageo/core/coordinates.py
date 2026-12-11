"""转换 OSM 几何并定义 PostGIS 入库时使用的空间参考。"""

import json

from psycopg2 import sql
from shapely import make_valid
from shapely.geometry import shape


WGS84_SRID = 4326


# 将 OSM 的闭合路径或关系转成有效的面几何。
def osm_polygon(factory, obj):
    area = shape(json.loads(factory.create_multipolygon(obj)))
    if not area.is_valid:
        area = make_valid(area)
    if area.is_empty or area.geom_type not in {"Polygon", "MultiPolygon"}:
        raise ValueError("OSM 对象没有可用的面几何")
    return area


# 将一个 GeoJSON 几何参数转成 PostGIS geometry，按需重投影。
def postgis_geometry(postgis_schema, target_srid=WGS84_SRID):
    geometry = sql.SQL("{}({}(%s::text), {})").format(
        sql.Identifier(postgis_schema, "st_setsrid"),
        sql.Identifier(postgis_schema, "st_geomfromgeojson"),
        sql.Literal(WGS84_SRID),
    )
    if target_srid == WGS84_SRID:
        return geometry
    return sql.SQL("{}({}, {})").format(
        sql.Identifier(postgis_schema, "st_transform"), geometry, sql.Literal(target_srid),
    )
