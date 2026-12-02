"""读取并验证一次采集任务所用的数据源和目标表。"""

import json
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from ..processing.layers import JC_TABLES, LAYER_GEOMETRIES, LAYERS


@dataclass(frozen=True)
class Source:
    """一条采集记录对应一个地址、一个图层和一组目标表。"""

    id: str
    provider: str
    format: str
    region: str
    layer: str
    url: str | None
    path: Path | None
    geometries: tuple[str, ...]
    country_code: str | None
    id_field: str | None
    level_field: str
    code_field: str
    crs: str | None
    longitude_field: str | None
    latitude_field: str | None
    encoding: str | None
    admin_tables: bool
    attribution: str | None
    license: str | None


# 验证用于原始数据缓存和成果路径的来源或区域 ID。
def region_key(value):
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", value):
        raise ValueError("区域 ID 须使用小写字母、数字、短横线或下划线")
    return value


# 可选文本配置按字段提示错误。
def _text(row, field, default=None):
    value = row.get(field, default)
    if value is not None and (not isinstance(value, str) or not value.strip()):
        raise ValueError(f"{field} 必须是非空字符串")
    return value


# 根据数据源配置文件所在的目录定位本地原始数据。
def _source(row, root):
    source_id = region_key(_text(row, "id") or "")
    region = region_key(_text(row, "region") or "")
    data_format = row.get("format")
    layer = row.get("layer")
    if data_format not in ("osm-pbf", "geojson", "csv", "shapefile") or layer not in LAYERS:
        raise ValueError("format 须为 osm-pbf、geojson、csv 或 shapefile，layer 须为已支持的地理图层")
    url = _text(row, "url")
    source_path = _text(row, "path")
    if bool(url) == bool(source_path):
        raise ValueError("url 和 path 需要填写一项")
    parts = urlsplit(url) if url else None
    if parts:
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise ValueError("url 须为 HTTP 或 HTTPS 数据地址")
    host = (parts.hostname or "").lower() if parts else ""
    default_provider = "osm" if data_format == "osm-pbf" else "geojson"
    if host == "poi86.com" or host.endswith(".poi86.com"):
        default_provider = "poi86"
    provider = _text(row, "provider", default_provider)
    if provider == "geofabrik":
        provider = "osm"
    formats_by_provider = {"osm": ("osm-pbf",), "poi86": ("geojson", "csv", "shapefile"), "geojson": ("geojson",)}
    if provider not in formats_by_provider or data_format not in formats_by_provider[provider]:
        raise ValueError("provider 和 format 不匹配，可用来源为 osm、poi86 和 geojson")

    supported = LAYER_GEOMETRIES[layer]
    geometries = row.get("geometries", list(supported))
    if not isinstance(geometries, list) or not geometries or any(item not in supported for item in geometries):
        raise ValueError(f"{layer} 的 geometries 须从 {', '.join(supported)} 中选择")
    if ("table" in row and row["table"] != JC_TABLES[layer]) or "tables" in row:
        raise ValueError(f"{layer} 的目标表统一为 {JC_TABLES[layer]}，请移除自定义 table 或 tables")
    if data_format == "csv" and "point" not in geometries:
        raise ValueError("CSV 只支持包含经纬度的点数据")

    country = _text(row, "country_code")
    if country and not re.fullmatch(r"[A-Za-z]{2}", country):
        raise ValueError("country_code 须为两位 ISO 国家代码")
    country = country.upper() if country else None
    admin_tables = row.get("admin_tables", False)
    if not isinstance(admin_tables, bool) or (admin_tables and (
        layer != "admin" or country not in (None, "CN") or "polygon" not in geometries
    )):
        raise ValueError("admin_tables 须为布尔值，启用时需选择中国 admin 图层的面数据")
    return Source(
        id=source_id, provider=provider, format=data_format, region=region, layer=layer, url=url,
        path=(root / source_path).resolve() if source_path else None,
        geometries=tuple(dict.fromkeys(geometries)),
        country_code="CN" if admin_tables else country, id_field=_text(row, "id_field"),
        level_field=_text(row, "level_field", "level"), code_field=_text(row, "code_field", "admin_code_cn"),
        crs=_text(row, "crs"), longitude_field=_text(row, "longitude_field"), latitude_field=_text(row, "latitude_field"),
        encoding=_text(row, "encoding"),
        admin_tables=admin_tables, attribution=_text(row, "attribution"), license=_text(row, "license"),
    )


# 先验证完整清单，再筛选当次运行的来源。
def load_sources(path, selected=()):
    path = path.resolve()
    payload = json.loads(path.read_text(encoding="utf-8-sig"))
    rows = payload.get("sources") if isinstance(payload, dict) else None
    if not isinstance(rows, list) or not rows:
        raise ValueError("数据源清单须包含非空的 sources 列表")
    sources = {}
    for number, row in enumerate(rows, start=1):
        if not isinstance(row, dict):
            raise ValueError(f"第 {number} 条数据源配置须为对象")
        try:
            source = _source(row, path.parent)
        except ValueError as exc:
            raise ValueError(f"第 {number} 条数据源配置有误：{exc}") from exc
        if source.id in sources:
            raise ValueError(f"数据源 ID 重复：{source.id}")
        sources[source.id] = source
    unknown = set(selected) - sources.keys()
    if unknown:
        raise ValueError(f"未找到数据源：{', '.join(sorted(unknown))}")
    return [source for source in sources.values() if not selected or source.id in selected]
