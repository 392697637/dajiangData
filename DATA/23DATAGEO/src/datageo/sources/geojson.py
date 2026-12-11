"""读取并校验 GeoJSON 数据源文件。"""

import json
from io import TextIOWrapper
from zipfile import BadZipFile, ZipFile


# 接收标准 WGS 84 FeatureCollection 或单个 Feature。
def read_geojson(path, *, allow_declared_crs=False):
    with path.open(encoding="utf-8-sig") as stream:
        return _parse_geojson(stream, allow_declared_crs=allow_declared_crs)


def read_geojson_zip(path):
    """读取包含一个 GeoJSON 图层的压缩包。"""
    try:
        with ZipFile(path) as archive:
            members = [item for item in archive.namelist() if item.lower().endswith(".geojson")]
            if len(members) != 1:
                raise ValueError("ZIP 须包含一个 GeoJSON 图层")
            with archive.open(members[0]) as raw, TextIOWrapper(raw, encoding="utf-8-sig") as stream:
                return _parse_geojson(stream)
    except BadZipFile as exc:
        raise ValueError("GeoJSON ZIP 已损坏或格式无效") from exc


def _parse_geojson(stream, *, allow_declared_crs=False):
    payload = json.load(stream)
    if not isinstance(payload, dict) or payload.get("type") not in ("FeatureCollection", "Feature"):
        error = payload.get("error") if isinstance(payload, dict) else None
        if isinstance(error, dict) and isinstance(error.get("message"), str):
            raise ValueError(f"地图服务查询失败：{error['message']}")
        raise ValueError("GeoJSON 数据须为 FeatureCollection 或 Feature")
    service_properties = payload.get("properties")
    if payload["type"] == "FeatureCollection" and (
        payload.get("exceededTransferLimit") is True or
        (isinstance(service_properties, dict) and service_properties.get("exceededTransferLimit") is True)
    ):
        raise ValueError("服务响应超过传输上限，请缩小查询范围或分别采集各页")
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
