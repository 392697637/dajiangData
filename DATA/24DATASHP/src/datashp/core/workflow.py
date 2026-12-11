"""调度 GeoJSON 读取、要素加工和 Shapefile 成果写入。"""

from pathlib import Path

from ..processing.geojson_features import collect_features
from ..processing.layers import GEOMETRIES
from ..sources.geojson import read_geojson
from .shapefile import ATTRIBUTION, LICENSE_URL, export_run


# 文件和写出器复用同一套 collect 回调，统一经 export_run 原子发布。
def _write_collection(source, output, settings, collect, wanted):
    return export_run(
        output, source, collect,
        {
            "wanted": wanted,
            "attribution": ATTRIBUTION,
            "license": LICENSE_URL,
        },
        settings,
    )


# 转换一个 GeoJSON 文件，返回本次运行的摘要字典。
def convert_file(source, output_dir, settings, wanted_categories=None):
    source = Path(source).resolve()
    if not source.is_file():
        raise FileNotFoundError(f"找不到 GeoJSON 文件：{source}")
    _, features = read_geojson(source)
    return _export(source, output_dir, settings, features, wanted_categories)


# 转换目录下全部 .geojson 文件，返回每个文件的摘要。
def convert_directory(source, output_dir, settings, wanted_categories=None):
    source = Path(source).resolve()
    if not source.is_dir():
        raise NotADirectoryError(f"不是目录：{source}")
    paths = sorted(source.rglob("*.geojson")) + sorted(source.rglob("*.json"))
    paths = list(dict.fromkeys(paths))
    if not paths:
        raise ValueError(f"目录下没有 GeoJSON 文件：{source}")
    return [convert_file(path, output_dir, settings, wanted_categories) for path in paths]


def _export(source, output_dir, settings, features, wanted_categories):
    wanted = [category for category in GEOMETRIES if not wanted_categories or category in wanted_categories]

    # 收集逻辑保持为回调，写出层只关心如何落盘。
    def collect(writer):
        return collect_features(features, writer, wanted)

    return _write_collection(source, output_dir, settings, collect, wanted)
