"""按地理图层组织 PostGIS 存储规则和表定义。"""

from .osm import GEOMETRY_TYPES_BY_LAYER


__all__ = ["GEOMETRY_TYPES_BY_LAYER"]
