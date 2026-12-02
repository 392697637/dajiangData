"""导入 POI86 提供的 GeoJSON、CSV 和 Shapefile 数据。"""

import csv
import math
from contextlib import ExitStack, contextmanager
from datetime import date
from pathlib import Path, PurePosixPath
from zipfile import ZipFile, is_zipfile

from ..download import download_source
from ..geojson import read_geojson


_SUFFIXES = {"geojson": ".geojson", "csv": ".csv", "shapefile": ".zip"}
_WGS_PAIRS = (("wgs84_lon", "wgs84_lat"), ("wgs84_lng", "wgs84_lat"), ("WGS84经度", "WGS84纬度"))
_COMMON_PAIRS = (("longitude", "latitude"), ("lng", "lat"), ("lon", "lat"), ("经度", "纬度"))


def _check_file(path, file_format):
    """识别网页形式的下载说明和不完整的 Shapefile 下载。"""
    with path.open("rb") as stream:
        beginning = stream.read(512).removeprefix(b"\xef\xbb\xbf").lstrip().lower()
    if beginning.startswith(b"<"):
        raise ValueError("POI86 地址返回了网页。请配置实际数据直链，或用 path 导入已取得的文件")
    if file_format == "shapefile" and not is_zipfile(path):
        raise ValueError("POI86 的远程 Shapefile 需要提供包含 .shp 和 .dbf 的 ZIP 数据文件")
    if file_format == "geojson":
        read_geojson(path, allow_declared_crs=True)


def fetch_file(session, settings, source, *, refresh=False):
    """读取本机路径，或下载并缓存实际的数据文件。"""
    if source.url:
        return download_source(
            session, settings, source, _SUFFIXES[source.format],
            lambda path: _check_file(path, source.format), refresh=refresh,
        )
    return source.path, None


def _csv_fields(fields, source):
    """优先使用明确标记为 WGS84 的经纬度列。"""
    if source.longitude_field or source.latitude_field:
        pair = (source.longitude_field, source.latitude_field)
        if all(field in fields for field in pair):
            return pair, source.crs
        raise ValueError("CSV longitude_field 和 latitude_field 须同时对应表头")
    for pair in _WGS_PAIRS:
        if all(field in fields for field in pair):
            return pair, "EPSG:4326"
    for pair in _COMMON_PAIRS:
        if all(field in fields for field in pair):
            return pair, source.crs
    raise ValueError("找不到 POI86 CSV 经度和纬度列，请配置 longitude_field 和 latitude_field")


def _csv_features(rows, coordinate_fields):
    """把每行转换为点要素，几何缺失交由公共流程记录。"""
    for row in rows:
        point = None
        try:
            coordinates = [float(row[field]) for field in coordinate_fields]
            if all(math.isfinite(value) for value in coordinates):
                point = {"type": "Point", "coordinates": coordinates}
        except (ValueError, TypeError):
            pass
        feature_id = row.get("id") or row.get("POI编号") or row.get("唯一编号")
        yield {"type": "Feature", "id": feature_id, "properties": row, "geometry": point}


def _shape_features(reader):
    """逐条读取形状和 DBF 属性。"""
    for item in reader.iterShapeRecords():
        fields = {key: val.isoformat() if isinstance(val, date) else val
                  for key, val in item.record.as_dict().items()}
        geometry = item.shape.__geo_interface__ if item.shape.shapeType else None
        yield {"type": "Feature", "id": fields.get("id"), "geometry": geometry, "properties": fields}


@contextmanager
def _open_shape(path, source):
    """读取本地 Shapefile 或 ZIP 内的一个图层，无需解压到磁盘。"""
    import shapefile

    with ExitStack() as stack:
        encoding = source.encoding
        if is_zipfile(path):
            archive = stack.enter_context(ZipFile(path))
            members = {name.casefold(): name for name in archive.namelist() if not name.endswith("/")}
            shapes = [name for name in members if name.endswith(".shp")]
            if len(shapes) != 1:
                raise ValueError("Shapefile ZIP 内应包含一个图层")
            stem = str(PurePosixPath(shapes[0]).with_suffix(""))

            def member(extension):
                return members.get(stem + extension)

            if member(".dbf") is None:
                raise ValueError("Shapefile ZIP 缺少同名 .dbf 文件")
            files = {key: stack.enter_context(archive.open(member("." + key)))
                     for key in ("shp", "shx", "dbf") if member("." + key)}
            if not encoding and member(".cpg"):
                encoding = archive.read(member(".cpg")).decode("ascii").strip()
            crs = source.crs or (archive.read(member(".prj")).decode("utf-8-sig") if member(".prj") else None)
            reader = stack.enter_context(shapefile.Reader(**files, encoding=_shape_encoding(encoding)))
        else:
            if not path.with_suffix(".dbf").is_file():
                raise ValueError("Shapefile 缺少同名 .dbf 文件")
            prj = path.with_suffix(".prj")
            cpg = path.with_suffix(".cpg")
            if not encoding and cpg.is_file():
                encoding = cpg.read_text(encoding="ascii").strip()
            crs = source.crs or (prj.read_text(encoding="utf-8-sig") if prj.is_file() else None)
            reader = stack.enter_context(shapefile.Reader(str(path), encoding=_shape_encoding(encoding)))
        if not crs:
            raise ValueError("Shapefile 缺少 .prj，请在清单中声明 crs")
        yield {}, _shape_features(reader), crs


def _shape_encoding(encoding):
    """采用文件声明的代码页，默认 UTF-8。"""
    return f"cp{encoding}" if encoding and encoding.isdigit() else encoding or "utf-8"


@contextmanager
def open_dataset(path: Path, source):
    """获取元数据、要素迭代器和原始坐标系。"""
    if source.format == "geojson":
        header, features = read_geojson(path, allow_declared_crs=True)
        crs = source.crs
        if not crs and header.get("crs") is not None:
            try:
                crs = header["crs"]["properties"]["name"]
            except (KeyError, TypeError) as exc:
                raise ValueError("无法识别 GeoJSON 原始坐标系，请在清单中声明 crs") from exc
        yield header, features, crs or "EPSG:4326"
    elif source.format == "csv":
        with path.open(encoding=source.encoding or "utf-8-sig", newline="") as stream:
            rows = csv.DictReader(stream)
            coordinate_fields, crs = _csv_fields(rows.fieldnames or (), source)
            if not crs:
                raise ValueError("CSV 需提供 WGS84 经纬度列，或在清单中声明原始 crs")
            yield {}, _csv_features(rows, coordinate_fields), crs
    else:
        with _open_shape(path, source) as data:
            yield data
