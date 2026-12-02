"""从 Geofabrik 目录或 OSM Planet 下载 PBF 数据。"""

import re
from dataclasses import dataclass
from .download import download_file


@dataclass(frozen=True)
class Region:
    """一个可下载的区域和其国家代码提示。"""

    id: str
    name: str
    url: str
    parent: str | None = None
    country_code: str | None = None


# 验证用于下载缓存和成果路径的区域 ID。
def region_key(value):
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", value):
        raise ValueError("区域 ID 须使用小写字母、数字、短横线或下划线")
    return value


# 只列出目录中有 PBF 下载项的区域。多国提取包按要素自身标签判断国家。
def read_catalog(session, settings):
    with session.get(settings.index_url, timeout=settings.timeout) as response:
        response.raise_for_status()
        payload = response.json()

    regions = {}
    for feature in payload["features"]:
        properties = feature["properties"]
        url = properties.get("urls", {}).get("pbf")
        if not url:
            continue
        key = region_key(properties["id"])
        codes = properties.get("iso3166-1:alpha2") or []
        if isinstance(codes, str):
            codes = [codes]
        regions[key] = Region(key, properties.get("name") or key, url, properties.get("parent"),
                              codes[0].upper() if len(codes) == 1 else None)
    regions["world"] = Region("world", "OSM Planet", settings.planet_url)
    return regions


# 检查原始文件是否带有 OSM PBF 文件头。
def validate_pbf(path):
    with path.open("rb") as stream:
        if b"OSMHeader" not in stream.read(128):
            raise ValueError("下载内容缺少 OSM PBF 文件头")


# 保存 Geofabrik 区域或 Planet 的 PBF 文件。
def download_extract(session, settings, region, refresh=False):
    cache = settings.cache_dir / f"{region.id}.osm.pbf"
    return download_file(session, region.url, cache, settings.timeout, validate_pbf, refresh)
