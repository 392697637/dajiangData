"""把 OSM 要素处理和成果写入串联成一次转换任务。"""

import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from ..processing.admin import ADMIN_LEVELS
from ..processing.extract import extract_features
from .geojson import export_run


# 将一次 OSM 转换写入选定的成果位置。
def export_features(path, output, region, country_hint, levels, layers, categories, wanted_levels,
                    source_url, location_index, database=None, admin_tables=False):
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

    if database is not None:
        from ..storage.storage import save_to_database

        return save_to_database(database, region, collect)

    return export_run(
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
        },
    )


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
