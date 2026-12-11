"""读取并验证一次采集任务所用的数据源和目标表。"""

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from ..processing.layers import GEOMETRIES, JC_TABLES, LAYER_GEOMETRIES, LAYERS
from ..processing.levels import LEVEL_NAMES


OSM_FORMATS = ("osm-pbf", "osm-xml")
FORMATS_BY_PROVIDER = {
    "osm": (*OSM_FORMATS, "shapefile"),
    "osm-fr": ("osm-pbf",),
    "overpass": ("osm-xml",),
    "poi86": ("geojson", "csv", "shapefile"),
    "geoboundaries": ("geojson",),
    "geojson": ("geojson",),
    "geojson-cn": ("geojson",),
    "arcgis-online": ("geojson",),
    "hk-csdi": ("geojson",),
    "hk-data-gov": ("geojson",),
    "china-geodata": ("geojson",),
    "hdx": ("geojson-zip",),
    "open-meteo": ("geocoding-json",),
    "geonames": ("geonames-zip",),
}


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
    bbox: tuple[float, float, float, float] | None = None
    property_map: dict[str, str] = field(default_factory=dict)
    admin_level: str | None = None
    source_page: str | None = None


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


def _overpass_bbox(value):
    if not isinstance(value, list) or len(value) != 4 or any(
        type(coordinate) not in (int, float) for coordinate in value
    ):
        raise ValueError("Overpass 的 bbox 须填写 [西经度, 南纬度, 东经度, 北纬度]")
    west, south, east, north = value
    if not (-180 <= west < east <= 180 and -90 <= south < north <= 90):
        raise ValueError("bbox 须为有效的 WGS 84 范围且西、南坐标小于东、北坐标")
    return tuple(map(float, value))


# 根据数据源配置文件所在的目录定位本地原始数据。
def _source(row, root):
    source_id = region_key(_text(row, "id") or "")
    region = region_key(_text(row, "region") or "")
    data_format = _text(row, "format")
    layer = _text(row, "layer")
    if layer not in LAYERS and layer != "all":
        raise ValueError("layer 须为已支持的地理图层，OSM 数据也可填写 all")
    url = _text(row, "url")
    source_page = _text(row, "source_page")
    if source_page:
        page = urlsplit(source_page)
        if page.scheme not in ("http", "https") or not page.hostname:
            raise ValueError("source_page 须为 HTTP 或 HTTPS 数据说明页")
    source_path = _text(row, "path")
    if bool(url) == bool(source_path):
        raise ValueError("url 和 path 需要填写一项")
    parts = urlsplit(url) if url else None
    if parts:
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise ValueError("url 须为 HTTP 或 HTTPS 数据地址")
    host = (parts.hostname or "").lower() if parts else ""
    default_provider = "osm" if data_format in OSM_FORMATS or host == "download.geofabrik.de" else "geojson"
    if host == "poi86.com" or host.endswith(".poi86.com"):
        default_provider = "poi86"
    provider = _text(row, "provider", default_provider)
    if provider == "geofabrik":
        provider = "osm"
    if provider not in FORMATS_BY_PROVIDER:
        raise ValueError(f"未知 provider：{provider}")
    if data_format not in FORMATS_BY_PROVIDER[provider]:
        raise ValueError(f"{provider} 的 format 须从 {', '.join(FORMATS_BY_PROVIDER[provider])} 中选择")
    if layer == "all" and not (data_format in OSM_FORMATS or (provider == "osm" and data_format == "shapefile")):
        raise ValueError("layer=all 适用于 OSM 提取包和 Geofabrik Shapefile ZIP")
    if provider == "poi86" and url and re.fullmatch(r"/poi/[^?#]+\.html?", parts.path, re.IGNORECASE):
        raise ValueError("POI86 的 url 须为数据文件地址，说明页可填写 source_page")
    bbox = None
    if provider == "overpass":
        if not url:
            raise ValueError("Overpass 须填写 API 的 url")
        bbox = _overpass_bbox(row.get("bbox"))
    elif "bbox" in row:
        raise ValueError("bbox 用于 Overpass，其他服务的范围通过 url 指定")

    supported = GEOMETRIES if layer == "all" else LAYER_GEOMETRIES[layer]
    geometries = row.get("geometries", list(supported))
    if not isinstance(geometries, list) or not geometries or any(item not in supported for item in geometries):
        raise ValueError(f"{layer} 的 geometries 须从 {', '.join(supported)} 中选择")
    if ("table" in row and (layer == "all" or row["table"] != JC_TABLES[layer])) or "tables" in row:
        raise ValueError("目标表由图层决定，请移除自定义 table 或 tables")
    if data_format == "csv" and "point" not in geometries:
        raise ValueError("CSV 只支持包含经纬度的点数据")
    if data_format in ("geocoding-json", "geonames-zip") and layer != "place":
        raise ValueError(f"{data_format} 用于 place 地名点图层")

    country = _text(row, "country_code")
    if country and not re.fullmatch(r"[A-Za-z]{2}", country):
        raise ValueError("country_code 须为两位 ISO 国家代码")
    country = country.upper() if country else None
    if data_format in ("geocoding-json", "geonames-zip") and country is None:
        raise ValueError(f"{data_format} 须填写 country_code")
    admin_tables = row.get("admin_tables", False)
    if admin_tables is True and provider == "osm" and data_format == "shapefile":
        raise ValueError("Geofabrik SHP 用于统一 jc_admin 表，省市县业务基础表请使用 PBF")
    if not isinstance(admin_tables, bool) or (admin_tables and (
        layer != "admin" or country not in (None, "CN") or "polygon" not in geometries
    )):
        raise ValueError("admin_tables 须为布尔值，启用时需选择中国 admin 图层的面数据")
    property_map = row.get("property_map", {})
    if not isinstance(property_map, dict) or any(
        not target.strip() or not isinstance(original, str) or not original.strip()
        for target, original in property_map.items()
    ):
        raise ValueError("property_map 须为统一字段名到原始字段名的对象")
    admin_level = _text(row, "admin_level")
    if (property_map or admin_level) and data_format in OSM_FORMATS:
        raise ValueError("OSM 数据使用内置的标签规则")
    if admin_level and (layer != "admin" or admin_level not in LEVEL_NAMES):
        raise ValueError("admin_level 须为 admin 图层的行政级别名")
    return Source(
        id=source_id, provider=provider, format=data_format, region=region, layer=layer, url=url,
        path=(root / source_path).resolve() if source_path else None,
        geometries=tuple(dict.fromkeys(geometries)),
        country_code="CN" if admin_tables else country, id_field=_text(row, "id_field"),
        level_field=_text(row, "level_field", "level"), code_field=_text(row, "code_field", "admin_code_cn"),
        crs=_text(row, "crs"), longitude_field=_text(row, "longitude_field"), latitude_field=_text(row, "latitude_field"),
        encoding=_text(row, "encoding"),
        admin_tables=admin_tables, attribution=_text(row, "attribution"), license=_text(row, "license"),
        bbox=bbox, property_map=property_map, admin_level=admin_level, source_page=source_page,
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
