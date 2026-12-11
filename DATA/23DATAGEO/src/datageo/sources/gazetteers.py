"""将地名查询结果和按国家下载的 GeoNames 数据转换为点要素。"""

import csv
import json
from contextlib import contextmanager
from io import TextIOWrapper
from zipfile import BadZipFile, ZipFile


def _point(properties):
    geometry = None
    try:
        lon = float(properties["longitude"])
        lat = float(properties["latitude"])
        geometry = {"type": "Point", "coordinates": [lon, lat]}
    except (KeyError, TypeError, ValueError):
        pass
    return {"type": "Feature", "id": properties["id"], "properties": properties, "geometry": geometry}


def open_meteo_features(path, country_code):
    with path.open(encoding="utf-8-sig") as stream:
        payload = json.load(stream)
    results = payload.get("results") if isinstance(payload, dict) else None
    if not isinstance(results, list) or not results:
        raise ValueError("地名接口在指定范围内未返回结果")
    if any(not isinstance(row, dict) or row.get("id") is None or row.get("country_code") != country_code
           for row in results):
        raise ValueError("地名接口返回了无效记录或超出 country_code 的结果")
    return (_point(row) for row in results)


_GEONAMES_COLUMNS = (
    "id", "name", "ascii_name", "aliases", "latitude", "longitude", "feature_class", "place_type",
    "country_code", "country_code_2", "admin1", "admin2", "admin3", "admin4", "population",
    "elevation", "dem", "timezone", "modified",
)


@contextmanager
def open_geonames(path, country_code):
    """从官方国家 ZIP 流式读取聚落记录。"""
    try:
        with ZipFile(path) as archive, archive.open(f"{country_code}.txt") as raw:
            with TextIOWrapper(raw, encoding="utf-8", newline="") as stream:
                rows = csv.DictReader(stream, fieldnames=_GEONAMES_COLUMNS, delimiter="\t")
                yield (_point(row) for row in rows
                       if row["country_code"] == country_code and row["feature_class"] == "P")
    except (BadZipFile, KeyError) as exc:
        raise ValueError(f"GeoNames ZIP 缺少有效的 {country_code}.txt") from exc


def validate_geonames(path, country_code):
    with open_geonames(path, country_code) as features:
        if next(features, None) is None:
            raise ValueError(f"GeoNames ZIP 未包含 {country_code} 的聚落")
    with ZipFile(path) as archive:
        if archive.testzip() is not None:
            raise ValueError("GeoNames ZIP 校验失败")
