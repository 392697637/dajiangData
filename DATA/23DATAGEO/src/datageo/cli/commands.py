"""执行区域查询、数据源采集和本地转换命令。"""

import sys

import requests

from ..config import load_settings
from ..processing.admin import ADMIN_LEVEL_OPTIONS
from ..processing.levels import load_level_map
from ..sources.catalog import load_sources, region_key
from ..sources.geofabrik.client import Region, download_extract, read_catalog
from ..processing.layers import GEOMETRIES, LAYERS


_COMMAND_ERRORS = (OSError, ValueError, RuntimeError, ImportError, KeyError)


# 将命令行选项组装成转换任务。
def convert_extract(args, settings, path, region, source_url=None, country_hint=None):
    from ..core.workflow import run_conversion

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
def run_command(args, logger):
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
        maintenance = args.command in {"backup-db", "clear-db", "reset-db"}
        settings = load_settings(
            save_to_db=maintenance or args.command == "init-db" or admin_tables or getattr(args, "save_to_db", False),
            database_schema="public" if admin_tables else None,
        )
        if args.command == "init-db":
            from ..storage.storage import initialize_database

            print(initialize_database(settings.database, args.layer))
            return 0
        if maintenance:
            from ..storage.maintenance import maintain_tables

            result = maintain_tables(settings.database, args.layer, args.command.removesuffix("-db"))
            logger.info("%s 完成\n%s", args.command, result)
            print(result)
            return 0
        if args.command == "convert":
            result = convert_extract(args, settings, args.input, region_key(args.region))
            logger.info("转换完成 %s", result)
            print(result)
            return 0

        with requests.Session() as session:
            if args.command == "run":
                from ..core.workflow import run_configured_source

                session.headers["User-Agent"] = "DATAGEO/0.1 (public geospatial data import CLI)"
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
