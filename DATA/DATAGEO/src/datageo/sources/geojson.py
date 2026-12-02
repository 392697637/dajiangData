"""读取并校验 GeoJSON 数据源文件。"""

import json


# 接收标准 WGS 84 FeatureCollection 或单个 Feature。
def read_geojson(path, *, allow_declared_crs=False):
    with path.open(encoding="utf-8-sig") as stream:
        payload = json.load(stream)
    if not isinstance(payload, dict) or payload.get("type") not in ("FeatureCollection", "Feature"):
        raise ValueError("GeoJSON 数据须为 FeatureCollection 或 Feature")
    if payload.get("crs") is not None and not allow_declared_crs:
        crs = payload["crs"]
        properties = crs.get("properties") if isinstance(crs, dict) else None
        name = properties.get("name") if isinstance(properties, dict) else None
        if name not in ("EPSG:4326", "urn:ogc:def:crs:EPSG::4326", "urn:ogc:def:crs:OGC:1.3:CRS84"):
            raise ValueError("GeoJSON 坐标须为 WGS 84 经纬度")
    features = payload.get("features") if payload["type"] == "FeatureCollection" else [payload]
    if not isinstance(features, list):
        raise ValueError("GeoJSON 的 features 须为数组")
    return payload, features
