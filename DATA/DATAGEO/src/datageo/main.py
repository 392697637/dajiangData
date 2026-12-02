"""提供区域目录查询、在线采集与离线转换入口。"""

import argparse
import re
import sys
from pathlib import Path

import requests

from .config import PROJECT_ROOT, load_settings
from .core.logger import run_logger
from .processing.admin import ADMIN_LEVEL_OPTIONS
from .processing.layers import LAYERS
from .processing.levels import LEVEL_NAMES, load_level_map
from .sources.catalog import GEOMETRIES, load_sources
from .sources.osm import Region, download_extract, read_catalog, region_key


_COMMAND_ERRORS = (OSError, ValueError, RuntimeError, ImportError, KeyError)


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


# 将命令行选项组装成转换任务。
def convert_extract(args, settings, path, region, source_url=None, country_hint=None):
    from .core.workflow import run_conversion

    if not path.is_file():
        raise FileNotFoundError(f"找不到 OSM 文件：{path}")
    output = (args.output or settings.output_dir).resolve()
    requested_layers = args.layer or ["admin"]
    admin_tables = args.save_admin_to_db
    job = {
        "path": str(path.resolve()),
        "output": str(output),
        "region": region,
        "country_hint": "CN" if admin_tables else args.country_code or country_hint,
        "levels": load_level_map(args.level_map),
        "layers": [layer for layer in LAYERS if layer in requested_layers or "all" in requested_layers],
        "categories": ["polygon"] if admin_tables else sorted(set(args.geometry or GEOMETRIES)),
        "wanted_levels": args.level or [],
        "source_url": source_url,
        "database": settings.database,
        "admin_tables": admin_tables,
    }
    print(f"开始转换 {path}", file=sys.stderr, flush=True)
    return run_conversion(job, disk_index=args.disk_index)


# 命令执行失败时退出非零并保留其它已完成区域的输出。
def _run_command(args, logger):
    try:
        logger.info("开始执行 %s", args.command)
        admin_tables = getattr(args, "save_admin_to_db", False)
        if admin_tables:
            if args.country_code not in (None, "CN") or set(args.layer or ["admin"]) != {"admin"}:
                raise ValueError("--save-admin-to-db 用于中国行政区划 admin 图层")
            if set(args.geometry or ["polygon"]) != {"polygon"}:
                raise ValueError("--save-admin-to-db 写入 polygon 行政面")
            if not set(args.level or []).issubset(ADMIN_LEVEL_OPTIONS):
                raise ValueError("--save-admin-to-db 的 --level 支持 province、city、county 或 4、5、6")
        settings = load_settings(
            save_to_db=admin_tables or getattr(args, "save_to_db", False),
            database_schema="public" if admin_tables else None,
        )
        if args.command == "convert":
            result = convert_extract(args, settings, args.input, region_key(args.region))
            logger.info("转换完成 %s", result)
            print(result)
            return 0

        with requests.Session() as session:
            if args.command == "run":
                from .core.workflow import run_configured_source

                output = (args.output or settings.output_dir).resolve()
                sources = load_sources(args.config, args.source or ())
                failed = False
                for source in sources:
                    logger.info("开始采集 %s", source.id)
                    try:
                        result = run_configured_source(session, settings, source, output, refresh=args.refresh)
                    except _COMMAND_ERRORS as exc:
                        failed = True
                        logger.error("%s 采集失败：%s", source.id, exc)
                        print(f"{source.id} 采集失败：{exc}", file=sys.stderr)
                        continue
                    logger.info("完成采集 %s %s", source.id, result)
                    print(result, flush=True)
                return int(failed)

            if args.command == "regions":
                for region in sorted(read_catalog(session, settings).values(), key=lambda item: item.id):
                    if args.parent is None or region.parent == args.parent:
                        print(f"{region.id}\t{region.name}\t{region.country_code or ''}")
                logger.info("区域目录读取完成")
                return 0

            requested = list(dict.fromkeys(map(region_key, args.region)))
            regions = read_catalog(session, settings) if any(key != "world" for key in requested) else {}
            regions["world"] = Region("world", "OSM Planet", settings.planet_url)
            missing = [key for key in requested if key not in regions]
            if missing:
                raise ValueError("找不到下载区域，请先运行 datageo regions：" + ", ".join(missing))
            for key in requested:
                region = regions[key]
                if admin_tables and region.country_code not in (None, "CN"):
                    raise ValueError(f"{region.id} 的国家代码是 {region.country_code}，请选择中国区域")
                logger.info("准备 %s 的 OSM 数据", region.id)
                print(f"准备 {region.id} 的 OSM 数据", file=sys.stderr, flush=True)
                path = download_extract(session, settings, region, args.refresh)
                result = convert_extract(args, settings, path, key, region.url, region.country_code)
                logger.info("采集完成 %s", result)
                print(result, flush=True)
        return 0
    except _COMMAND_ERRORS as exc:
        logger.error("采集失败：%s", exc)
        print(f"采集失败：{exc}", file=sys.stderr)
        return 1


# 为命令打开按日期命名的日志，命令结束后释放句柄。
def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        with run_logger(PROJECT_ROOT / "logs") as logger:
            return _run_command(args, logger)
    except OSError as exc:
        print(f"日志初始化失败：{exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
