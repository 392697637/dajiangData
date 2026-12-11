"""声明 DATASHP 命令及参数。"""

import argparse
from pathlib import Path

from ..config import CRS_OPTIONS
from ..processing.layers import CATEGORIES


def build_parser():
    parser = argparse.ArgumentParser(description="把 GeoJSON 批量转换为 Shapefile，按点、线、面分层")
    commands = parser.add_subparsers(dest="command", required=True)

    convert = commands.add_parser("convert", help="转换 GeoJSON 文件或目录为 Shapefile")
    convert.add_argument("--input", required=True, type=Path, help="GeoJSON 文件或包含 GeoJSON 的目录")
    convert.add_argument("--output", type=Path, help="输出目录，默认使用项目配置")
    convert.add_argument("--layer", action="append", choices=CATEGORIES,
                         help="只输出指定几何类别（point/line/polygon），可重复，默认全部")
    convert.add_argument("--crs", choices=CRS_OPTIONS, help="目标坐标系声明，默认使用项目配置")
    convert.add_argument("--encoding", choices=("utf-8", "gbk"), help="属性编码，默认使用项目配置")

    commands.add_parser("settings", help="查看当前配置和输出目录")
    return parser
