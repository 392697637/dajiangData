"""声明 DATAGEO 命令及参数。"""

import argparse
import re
from pathlib import Path

from ..processing.levels import LEVEL_NAMES
from ..processing.layers import GEOMETRIES, LAYERS


# 同时接受语义级别、原始数字和输出目录中使用的级别名。
def level_filter(value):
    if value in LEVEL_NAMES or value == "unclassified":
        return value
    if re.fullmatch(r"[0-9]{1,2}", value):
        return int(value)
    if re.fullmatch(r"admin_level_[0-9]{2}", value):
        return value
    raise argparse.ArgumentTypeError("级别应为 country/province/city/county/township/village 或原始 admin_level")


# 国家代码是区划级别映射提示，优先保留要素本身的 ISO 标签。
def country_code(value):
    if not re.fullmatch(r"[A-Za-z]{2}", value):
        raise argparse.ArgumentTypeError("国家代码应为两位 ISO 字母，如 CN")
    return value.upper()


# 为在线和离线转换声明一组共同的输出选项。
def add_export_options(parser):
    parser.add_argument("--layer", action="append", choices=(*LAYERS, "all"), help="要素图层，可重复，默认 admin")
    parser.add_argument("--geometry", action="append", choices=GEOMETRIES, help="输出的几何类型，可重复，默认全部")
    parser.add_argument("--level", action="append", type=level_filter, help="筛选 admin 图层的行政级别，可重复")
    parser.add_argument("--country-code", type=country_code, help="缺少国家标签时使用的 ISO 代码")
    parser.add_argument("--level-map", type=Path, help="自定义国家行政级别映射 JSON")
    target = parser.add_mutually_exclusive_group()
    target.add_argument("--output", type=Path, help="GeoJSON 输出目录，默认使用项目配置")
    target.add_argument("--save-to-db", action="store_true", help="使用项目数据库配置写入 PostGIS")
    target.add_argument("--save-admin-to-db", action="store_true", help="将中国省、市、县行政面写入 public.jc_sheng、jc_shi、jc_xian")
    parser.add_argument("--disk-index", action="store_true", help="使用磁盘节点索引，大文件和全球提取包自动启用")


# 区域必须显式指定，避免把全球下载当成默认操作。
def build_parser():
    parser = argparse.ArgumentParser(description="从多个数据源采集公开地理数据，导出 GeoJSON 或写入 PostGIS")
    commands = parser.add_subparsers(dest="command", required=True)
    for command, description in (
        ("init-db", "创建 jc_ 图层表，默认也创建省、市、县基础表"),
        ("backup-db", "按时间备份 jc_ 图层表"),
        ("clear-db", "按时间备份并清空 jc_ 图层表"),
        ("reset-db", "按时间备份并重建 jc_ 图层表"),
    ):
        database = commands.add_parser(command, help=description)
        database.add_argument("--layer", action="append", choices=LAYERS, help="选择图层，可重复，默认全部八类")
    catalog = commands.add_parser("regions", help="查看 Geofabrik 下载区域 ID")
    catalog.add_argument("--parent", help="只显示指定父区域的直接下级")

    fetch = commands.add_parser("fetch", help="下载 PBF 并导出 GeoJSON 或写入 PostGIS")
    fetch.add_argument("--region", action="append", required=True, help="Geofabrik 区域 ID 或 world，可重复")
    fetch.add_argument("--refresh", action="store_true", help="重新下载源文件")
    add_export_options(fetch)

    convert = commands.add_parser("convert", help="将已有 OSM XML 或 PBF 转成 GeoJSON 或写入 PostGIS")
    convert.add_argument("--input", required=True, type=Path, help="本地 .osm 或 .osm.pbf 文件")
    convert.add_argument("--region", required=True, help="输出区域名称，如 china 或 world")
    add_export_options(convert)

    run = commands.add_parser("run", help="按清单采集多个网站或转换本地数据")
    run.add_argument("--config", type=Path, required=True, help="数据源清单 JSON")
    run.add_argument("--source", action="append", help="只运行指定数据源 ID，可重复")
    run.add_argument("--refresh", action="store_true", help="重新从网站下载")
    target = run.add_mutually_exclusive_group()
    target.add_argument("--output", type=Path, help="GeoJSON 输出目录")
    target.add_argument("--save-to-db", action="store_true", help="按清单写入对应 PostGIS 表")
    return parser
