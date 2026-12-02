"""将网站或本机的 GeoJSON 转成 DATAGEO 的点、线、面要素。"""

import hashlib
import json
import re

from shapely import force_2d, get_coordinates, make_valid
from shapely.errors import GEOSException
from shapely.geometry import mapping, shape

from ..processing.levels import CHINA_LEVELS, LEVEL_NAMES


_CATEGORIES = {
    "Point": "point", "MultiPoint": "point", "LineString": "line", "MultiLineString": "line",
    "Polygon": "polygon", "MultiPolygon": "polygon",
}


# 接收标准 WGS 84 FeatureCollection 或单个 Feature。
def read_geojson(path):
    with path.open(encoding="utf-8-sig") as stream:
        payload = json.load(stream)
    if not isinstance(payload, dict) or payload.get("type") not in ("FeatureCollection", "Feature"):
        raise ValueError("GeoJSON 数据须为 FeatureCollection 或 Feature")
    if payload.get("crs") is not None:
        crs = payload["crs"]
        properties = crs.get("properties") if isinstance(crs, dict) else None
        name = properties.get("name") if isinstance(properties, dict) else None
        if name not in ("EPSG:4326", "urn:ogc:def:crs:EPSG::4326", "urn:ogc:def:crs:OGC:1.3:CRS84"):
            raise ValueError("GeoJSON 坐标须为 WGS 84 经纬度")
    features = payload.get("features") if payload["type"] == "FeatureCollection" else [payload]
    if not isinstance(features, list):
        raise ValueError("GeoJSON 的 features 须为数组")
    return payload, features


# 将集合拆成独立几何，同时给拆分的要素生成可重跑的后缀。
def _geometry_parts(geometry, suffix=""):
    if geometry.geom_type == "GeometryCollection":
        for index, child in enumerate(geometry.geoms):
            yield from _geometry_parts(child, f"{suffix}/{index}")
    elif not geometry.is_empty:
        yield _CATEGORIES[geometry.geom_type], geometry, suffix


# 归一化行政字段，为省市县表保留编码、名称和国家提示。
def _admin_fields(properties, source):
    raw_level = properties.get(source["level_field"])
    level = str(raw_level) if raw_level is not None else "unclassified"
    if level not in LEVEL_NAMES and not re.fullmatch(r"admin_level_[0-9]{2}", level):
        level = CHINA_LEVELS.get(int(level), "unclassified") if re.fullmatch(r"[0-9]{1,2}", level) else "unclassified"
    code = properties.get(source["code_field"])
    properties.update(
        level=level, name=properties.get("name"), name_zh=properties.get("name_zh") or properties.get("name:zh"),
        country_code=properties.get("country_code") or source["country_code"],
        admin_code_cn=str(code) if code is not None else None,
    )
    return level


# 统一要素 ID 和几何类型，原有属性随成果写出。
def collect_features(features, writer, source, geometries):
    geometry_errors = 0
    for feature in features:
        if not isinstance(feature, dict) or feature.get("type") != "Feature" or not feature.get("geometry"):
            geometry_errors += 1
            continue
        raw_properties = feature.get("properties")
        if raw_properties is not None and not isinstance(raw_properties, dict):
            geometry_errors += 1
            continue
        properties = dict(raw_properties or {})
        feature_id = properties.get(source["id_field"]) if source["id_field"] else None
        if feature_id is None:
            feature_id = feature.get("id")
        if not isinstance(feature_id, (str, int, float)) or isinstance(feature_id, bool):
            identity = json.dumps(feature, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            feature_id = hashlib.sha256(identity.encode("utf-8")).hexdigest()

        layer = source["layer"]
        if layer == "admin":
            layer = _admin_fields(properties, source)
        try:
            geometry = force_2d(shape(feature["geometry"]))
            coordinates = get_coordinates(geometry)
            if not all(-180 <= x <= 180 and -90 <= y <= 90 for x, y in coordinates):
                raise ValueError("经纬度超出 WGS 84 范围")
            if not geometry.is_valid:
                geometry = make_valid(geometry)
            parts = list(_geometry_parts(geometry))
        except (AttributeError, GEOSException, KeyError, TypeError, ValueError):
            geometry_errors += 1
            continue

        for category, part, suffix in parts:
            if category in geometries:
                writer.add(category, layer, {
                    "type": "Feature", "id": f"{feature_id}{suffix}",
                    "geometry": mapping(part), "properties": properties,
                })
    return {"geometry_errors": geometry_errors, "relations_without_area": 0}
