"""把 OSM 要素处理和成果写入串联成一次转换任务。"""

import json
import subprocess
import sys
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from ..processing.admin import ADMIN_LEVELS
from ..processing.extract import extract_features
from ..processing.levels import load_level_map
from ..sources.download import download_file
from ..sources.geojson import collect_features, read_geojson
from ..sources.osm import validate_pbf
from .geojson import ATTRIBUTION, LICENSE_URL, export_run


# 两种数据格式共用同一套 GeoJSON 和 PostGIS 输出入口。
def _write_collection(output, region, collect, metadata, database, dataset=None):
    if database is not None:
        from ..storage import storage

        if dataset is not None:
            return storage.save_source_to_database(database, region, dataset, collect)
        return storage.save_to_database(database, region, collect)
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
            "source_url": source_url,
            "country_code_hint": country_hint,
            "requested_layers": layers,
            "requested_geometries": categories,
            "requested_levels": sorted(set(map(str, wanted_levels))),
            **({key: dataset[key] for key in ("source_id", "source_format", "attribution", "license")}
               if dataset is not None else {}),
        },
        database,
        dataset,
    )


# 下载清单中的一个来源，并沿用对应格式的解析和成果输出流程。
def run_configured_source(session, settings, source, output, *, refresh=False):
    from ..storage import GEOMETRY_TYPES_BY_LAYER

    geometries = tuple(category for category in source.geometries if category in GEOMETRY_TYPES_BY_LAYER[source.layer])
    if not geometries:
        raise ValueError(f"{source.id} 的 {source.layer} 图层与所选几何类型没有交集")

    path = source.path
    source_url = None
    if source.url:
        suffix = ".osm.pbf" if source.format == "osm-pbf" else ".geojson"
        digest = sha256(source.url.encode("utf-8")).hexdigest()[:16]
        cache = settings.cache_dir / "sources" / source.id / f"{digest}{suffix}"
        validate = validate_pbf if source.format == "osm-pbf" else read_geojson
        path = download_file(session, source.url, cache, settings.timeout, validate, refresh)
        parts = urlsplit(source.url)
        source_url = parts._replace(netloc=parts.netloc.rsplit("@", 1)[-1], query="", fragment="").geturl()
    if not path.is_file():
        raise FileNotFoundError(f"找不到数据源文件：{path}")

    dataset = {
        "source_id": source.id, "source_format": source.format, "source_url": source_url, "layer": source.layer,
        "attribution": source.attribution, "license": source.license,
        "tables": {category: source.tables[category] for category in geometries},
    }
    admin_tables = source.admin_tables and settings.database is not None
    if source.format == "osm-pbf":
        dataset["attribution"] = source.attribution or ATTRIBUTION
        dataset["license"] = source.license or LICENSE_URL
        return run_conversion({
            "path": str(path), "output": str(output), "region": source.region,
            "country_hint": source.country_code, "levels": load_level_map(), "layers": [source.layer],
            "categories": list(geometries), "wanted_levels": [], "source_url": source_url,
            "database": settings.database, "admin_tables": admin_tables, "dataset": dataset,
        })

    header, features = read_geojson(path)
    for key in ("attribution", "license"):
        if dataset[key] is None and isinstance(header.get(key), str):
            dataset[key] = header[key]
    fields = {name: getattr(source, name) for name in ("layer", "id_field", "level_field", "code_field", "country_code")}

    # 保存行政基础表时仅提取边界面，其他输出沿用清单的几何选择。
    def collect(writer):
        return collect_features(features, writer, fields, ("polygon",) if admin_tables else geometries)

    if admin_tables:
        from ..storage.storage import save_admin_to_database

        return save_admin_to_database(settings.database, source.region, [], collect)

    metadata = {
        "source_file": str(path), "source_url": source_url, "source_id": source.id, "source_format": source.format,
        "requested_layers": [source.layer], "requested_geometries": geometries,
        "attribution": dataset["attribution"], "license": dataset["license"],
    }
    return _write_collection(output, source.region, collect, metadata, settings.database, dataset)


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
