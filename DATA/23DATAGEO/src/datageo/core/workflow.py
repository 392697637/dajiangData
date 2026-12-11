"""调度 OSM 和 GeoJSON 的读取、转换与成果写入。"""

import json
import subprocess
import sys
from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory

from ..processing.admin import ADMIN_LEVELS
from ..processing.geojson_features import collect_features
from ..processing.layers import JC_TABLES, LAYERS
from ..processing.levels import load_level_map
from ..sources.catalog import OSM_FORMATS
from ..sources.download import download_source
from ..sources.download_links import resolve_boundary_url
from ..sources.gazetteers import open_geonames, open_meteo_features, validate_geonames
from ..sources.geofabrik import shapefile as geofabrik_shapes
from ..sources.geofabrik.client import validate_pbf
from ..sources.geofabrik.parser import extract_features
from ..sources.geojson import read_geojson, read_geojson_zip
from ..sources.overpass import query_url, validate_osm_xml
from ..sources.poi86 import client as poi86_client
from ..sources.poi86.mapping import map_layer as map_poi86_layer
from .geojson import ATTRIBUTION, LICENSE_URL, export_run


# 两种数据格式共用同一套 GeoJSON 和 PostGIS 输出入口。
def _write_collection(output, region, collect, metadata, database, dataset=None):
    if database is not None:
        from ..storage import storage

        source = dataset if dataset is not None else {
            "provider": "osm", "source_id": "osm", "source_url": metadata.get("source_url"),
            "attribution": ATTRIBUTION, "license": LICENSE_URL,
        }
        return storage.save_source_to_database(database, region, source, collect)
    if dataset is not None:
        output /= dataset["source_id"]
    return export_run(output, region, collect, metadata)


# 将一次 OSM 转换写入选定的成果位置。
def export_features(path, output, region, country_hint, levels, layers, categories, wanted_levels,
                    source_url, location_index, database=None, admin_tables=False, dataset=None):
    if admin_tables:
        from ..storage.storage import save_admin_to_database

        # 同时提取上级区划，供下级记录填写所属省、市信息。
        def collect_admin(writer):
            return extract_features(Path(path), writer, country_hint, levels, ["admin"], ["polygon"],
                                    tuple(ADMIN_LEVELS), location_index)

        return save_admin_to_database(database, region, wanted_levels, collect_admin)

    # 文件和数据库复用同一套要素解析和筛选逻辑。
    def collect(writer):
        return extract_features(Path(path), writer, country_hint, levels, layers, categories,
                                wanted_levels, location_index)

    return _write_collection(
        Path(output),
        region,
        collect,
        {
            "source_file": path,
            "provider": dataset["provider"] if dataset is not None else "osm",
            "source_url": source_url,
            "country_code_hint": country_hint,
            "requested_layers": layers,
            "requested_geometries": categories,
            "requested_levels": sorted(set(map(str, wanted_levels))),
            **({key: dataset[key] for key in (
                "source_id", "source_format", "attribution", "license", "target_table", "bbox"
            ) if key in dataset}
               if dataset is not None else {}),
        },
        database,
        dataset,
    )


# 下载清单中的一个来源，并沿用对应格式的解析和成果输出流程。
def run_configured_source(session, settings, source, output, *, refresh=False):
    geometries = source.geometries
    path = source.path
    source_url = None
    if source.provider == "poi86":
        path, source_url = poi86_client.fetch_file(session, settings, source, refresh=refresh)
    elif source.url:
        suffix, validate = {
            "osm-pbf": (".osm.pbf", validate_pbf),
            "osm-xml": (".osm", validate_osm_xml),
            "shapefile": (".zip", lambda path: geofabrik_shapes.validate_zip(path, source)),
            "geojson": (".geojson", read_geojson),
            "geojson-zip": (".zip", read_geojson_zip),
            "geocoding-json": (".json", lambda path: open_meteo_features(path, source.country_code)),
            "geonames-zip": (".zip", lambda path: validate_geonames(path, source.country_code)),
        }[source.format]
        path, source_url = download_source(
            session, settings, source, suffix, validate, refresh=refresh,
            url=query_url(source) if source.provider == "overpass" else None,
            resolve_url=(
                lambda url: resolve_boundary_url(session, settings.timeout, url)
            ) if source.provider == "geoboundaries" else None,
        )
    if not path.is_file():
        if source.source_page:
            raise FileNotFoundError(f"找不到数据文件 {path}，数据获取入口：{source.source_page}")
        raise FileNotFoundError(f"找不到数据源文件：{path}")

    dataset = {
        "source_id": source.id, "provider": source.provider, "source_format": source.format,
        "source_url": source_url,
        "attribution": source.attribution, "license": source.license,
    }
    if source.layer != "all":
        dataset.update(layer=source.layer, target_table=JC_TABLES[source.layer])
    if source.source_page:
        dataset["source_page"] = source.source_page
    if source.bbox is not None:
        dataset["bbox"] = source.bbox
    admin_tables = source.admin_tables and settings.database is not None
    if source.provider == "osm" and source.format == "shapefile":
        return _write_geofabrik_shapes(settings, source, output, path, dataset)
    if source.format in OSM_FORMATS:
        dataset["attribution"] = source.attribution or ATTRIBUTION
        dataset["license"] = source.license or LICENSE_URL
        return run_conversion({
            "path": str(path), "output": str(output), "region": source.region,
            "country_hint": source.country_code, "levels": load_level_map(),
            "layers": list(LAYERS) if source.layer == "all" else [source.layer],
            "categories": list(geometries), "wanted_levels": [], "source_url": source_url,
            "database": settings.database, "admin_tables": admin_tables, "dataset": dataset,
        })

    if source.provider == "poi86":
        dataset_context = poi86_client.open_dataset(path, source)
    elif source.format == "geocoding-json":
        dataset_context = nullcontext(({}, open_meteo_features(path, source.country_code), "EPSG:4326"))
    elif source.format == "geonames-zip":
        with open_geonames(path, source.country_code) as features:
            return _write_geojson_source(settings, source, output, path, dataset, geometries, admin_tables,
                                         {}, features, "EPSG:4326")
    else:
        reader = read_geojson_zip if source.format == "geojson-zip" else read_geojson
        header, features = reader(path)
        dataset_context = nullcontext((header, features, "EPSG:4326"))
    with dataset_context as (header, features, crs):
        return _write_geojson_source(settings, source, output, path, dataset, geometries, admin_tables,
                                     header, features, crs)


def _write_geofabrik_shapes(settings, source, output, path, dataset):
    crs = source.crs or "EPSG:4326"
    transformer = _projection(crs)
    dataset["attribution"] = source.attribution or ATTRIBUTION
    dataset["license"] = source.license or LICENSE_URL

    def collect(writer):
        return geofabrik_shapes.collect_shapefiles(path, source, writer, transformer)

    metadata = {
        **dataset, "source_file": str(path), "original_crs": crs,
        "country_code_hint": source.country_code,
        "requested_layers": list(LAYERS) if source.layer == "all" else [source.layer],
        "requested_geometries": source.geometries,
    }
    return _write_collection(output, source.region, collect, metadata, settings.database, dataset)


def _write_geojson_source(settings, source, output, path, dataset, geometries, admin_tables,
                          header, features, crs):
    """使用统一的几何流程处理已打开的 GeoJSON、CSV 或 Shapefile。"""
    for key in ("attribution", "license"):
        if dataset[key] is None and isinstance(header.get(key), str):
            dataset[key] = header[key]
    fields = {name: getattr(source, name) for name in (
        "layer", "id_field", "level_field", "code_field", "country_code", "admin_level"
    )}
    transformer = _projection(crs)

    def map_properties(properties):
        mapped = {
            field: properties[original] for field, original in source.property_map.items()
            if properties.get(field) is None and properties.get(original) is not None
        }
        if source.provider == "poi86":
            mapped.update(map_poi86_layer(source.layer, {**properties, **mapped}))
        return mapped

    def collect(writer):
        return collect_features(
            features, writer, fields, ("polygon",) if admin_tables else geometries,
            transformer=transformer,
            map_properties=map_properties if source.property_map or source.provider == "poi86" else None,
        )

    if admin_tables:
        from ..storage.storage import save_admin_to_database

        return save_admin_to_database(settings.database, source.region, [], collect)

    metadata = {
        **({"source_page": source.source_page} if source.source_page else {}),
        "source_file": str(path), "source_url": dataset["source_url"], "source_id": source.id,
        "provider": source.provider, "source_format": source.format, "original_crs": crs,
        "country_code_hint": source.country_code,
        "target_table": dataset["target_table"],
        "requested_layers": [source.layer], "requested_geometries": geometries,
        "attribution": dataset["attribution"], "license": dataset["license"],
    }
    return _write_collection(output, source.region, collect, metadata, settings.database, dataset)


def _projection(crs):
    """根据已知原始坐标系转换到 WGS84。"""
    if str(crs).upper() in {"EPSG:4326", "WGS84", "OGC:CRS84", "URN:OGC:DEF:CRS:EPSG::4326"}:
        return None
    from pyproj import CRS, Transformer
    from pyproj.exceptions import CRSError

    try:
        return Transformer.from_crs(CRS.from_user_input(crs), "EPSG:4326", always_xy=True)
    except CRSError as exc:
        raise ValueError("无法变换原始坐标系。请配置标准 CRS，或使用 WGS84 版本数据") from exc


# 根据文件体积和任务范围选择节点索引，大文件在独立子进程中转换。
def run_conversion(job, *, disk_index=False):
    path = Path(job["path"])
    world = job["region"] == "world"
    if not (disk_index or world or path.stat().st_size >= 256 * 1024 * 1024):
        return export_features(**job, location_index="flex_mem")

    output = Path(job["output"])
    output.mkdir(parents=True, exist_ok=True)
    index_type = "dense_file_array" if world else "sparse_file_array"
    # 使用相对索引文件名兼容 Windows 下含中文的目录。
    with TemporaryDirectory(prefix=".node-index-", dir=output) as folder:
        worker_job = {**job, "location_index": f"{index_type},nodes.idx"}
        completed = subprocess.run(
            [sys.executable, "-X", "utf8", "-m", "datageo.core.workflow"],
            input=json.dumps(worker_job),
            capture_output=True,
            encoding="utf-8",
            cwd=folder,
        )
        if completed.returncode:
            raise RuntimeError(completed.stderr.strip() or f"转换进程退出码：{completed.returncode}")
        return completed.stdout.strip()


# 内部转换子进程通过标准输入接收配置，进程退出时释放磁盘索引的原生句柄。
def _run_worker():
    job = json.load(sys.stdin)
    job["levels"] = {
        code: {int(original): value for original, value in mapping.items()}
        for code, mapping in job["levels"].items()
    }
    print(export_features(**job))


if __name__ == "__main__":
    try:
        _run_worker()
    except (OSError, RuntimeError, ValueError, ImportError) as exc:
        print(exc, file=sys.stderr)
        raise SystemExit(1)
