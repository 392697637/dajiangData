"""把 OSM 要素处理和成果写入串联成一次转换任务。"""

import json
import sys
from pathlib import Path

from ..processing.extract import extract_features
from ..storage.geojson import export_run


# 将一次 OSM 转换写入选定的成果位置。
def export_features(path, output, region, country_hint, levels, layers, categories, wanted_levels,
                    source_url, location_index, database=None, admin_tables=False):
    if admin_tables:
        from ..storage.admin import save_admin_to_database

        # 同时提取上级区划，供下级记录填写所属省、市信息。
        def collect_admin(writer):
            return extract_features(Path(path), writer, country_hint, levels, ["admin"], ["polygon"],
                                    ("province", "city", "county"), location_index)

        return save_admin_to_database(database, region, wanted_levels, collect_admin)

    # 文件和数据库复用同一套要素解析和筛选逻辑。
    def collect(writer):
        return extract_features(Path(path), writer, country_hint, levels, layers, categories,
                                wanted_levels, location_index)

    if database is not None:
        from ..storage.postgis import save_to_database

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
