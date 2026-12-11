"""读取并校验 GeoJSON 数据源文件。"""

import json
from pathlib import Path

from ..processing.layers import GEOMETRY_TYPES


# 接收标准 WGS 84 的 FeatureCollection、单个 Feature、GeometryCollection 或裸几何。
def read_geojson(path):
    document = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if not isinstance(document, dict):
        raise ValueError("GeoJSON 根节点必须是对象")
    return document, list(_iter_features(document))


# 把文档中的几何统一包装成要素，供后续 collect_features 处理。
def _iter_features(document):
    kind = document.get("type")
    if kind == "FeatureCollection":
        features = document.get("features", [])
        if not isinstance(features, list):
            raise ValueError("GeoJSON 的 features 须为数组")
        for feature in features:
            yield feature
    elif kind == "Feature":
        yield document
    elif kind == "GeometryCollection":
        for geometry in document.get("geometries", []):
            yield {"type": "Feature", "geometry": geometry, "properties": {}}
    elif kind in GEOMETRY_TYPES:
        yield {"type": "Feature", "geometry": document, "properties": {}}
    else:
        raise ValueError(f"不支持的 GeoJSON 类型：{kind}")
