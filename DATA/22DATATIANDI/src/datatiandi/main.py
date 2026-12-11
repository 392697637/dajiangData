"""解析天地图 POI 采集和导出参数。"""

import argparse
from copy import deepcopy
from datetime import datetime
import logging
from math import isfinite
import re

from .config import (
    DEFAULT_DISTRICT_GRID_SIZE_KM, DEFAULT_GRID_SIZE_M, DEFAULT_LAT, DEFAULT_LNG,
    DEFAULT_RADIUS_M, LOG_DIR, TIANDITU_CONFIG,
)
from .core.crawler import TiandituPOICrawler
from .core.poi_types import _print_poi_types, _save_poi_types_to_db, get_poi_types


# 配置按日期保存的采集日志，并复用已有日志处理器。
def setup_logging():
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("DATATIANDI")
    logger.setLevel(logging.INFO)
    logger.propagate = False
    filename = str(LOG_DIR / f"crawler_{datetime.now():%Y%m%d}.log")
    if not any(isinstance(h, logging.FileHandler) and h.baseFilename == filename for h in logger.handlers):
        handler = logging.FileHandler(filename, encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s - %(levelname)s - %(message)s"))
        logger.addHandler(handler)
    return logger


# 读取分类清单中的一级、二级名称，用于 all 或全部搜索。
def _extract_tianditu_search_keywords(types_data):
    if types_data.get("status") != "1":
        return []
    names = [
        category["name"]
        for group in types_data.get("types", [])
        for category in [group, *group.get("subtypes", [])]
        if category.get("name")
    ]
    return list(dict.fromkeys(names))


# 解析多个分类名称或六位分类编码，要求同一次输入使用同一种形式。
def _parse_types(value):
    values = [item.strip() for item in re.split("[,，|]", value)]
    if not all(values) or any(item.isdecimal() and not re.fullmatch("[0-9]{6}", item) for item in values):
        raise argparse.ArgumentTypeError("分类项须为名称或六位天地图分类编码，多项用逗号分隔")
    if any(item.isdecimal() for item in values) and not all(item.isdecimal() for item in values):
        raise argparse.ArgumentTypeError("分类名称和编码请分别传入")
    return list(dict.fromkeys(values))


# 校验项目 ID，确保它可以安全地拼接为 POI 表名。
def _parse_project_id(value):
    value = value.strip()
    if not value or not re.fullmatch(r"[A-Za-z0-9_]+", value):
        raise argparse.ArgumentTypeError("项目 ID 只能包含字母、数字、下划线，且不能为空")
    return value


# 定义查询范围、分类条件、输出模式和常用示例。
def build_parser():
    parser = argparse.ArgumentParser(
        description="天地图 POI 数据采集",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""调用示例（每条命令独立运行）

  按区县采集
    datatiandi --region "聊城市东昌府区"
    datatiandi --region "郑州市中原区" --keywords "学校"
    datatiandi --region 410102 --types "学校,医院" --export geojson
    datatiandi --region 410102 --grid-size-km 1 --keywords "公园" --output-geojson "中原区公园.geojson"

  按市、省或全国采集
    datatiandi --region "郑州市" --grid-size-km 5 --types "学校,公园" --export geojson
    datatiandi --region "河南省" --grid-size-km 10 --keywords "学校"
    datatiandi --region "中国" --keywords "学校" --export db

  按中心点和半径查询
    datatiandi --lat 34.72 --lng 113.62 --radius 1000 --keywords "学校" --export geojson
    datatiandi --lat 34.72 --lng 113.62 --radius 5000 --keywords "大专院校" --types 160105

  按自定义矩形采集
    datatiandi --bounds 113.55 34.65 113.75 34.80 --grid-size-km 2 --keywords "学校" --export geojson
    datatiandi --lat-min 34.65 --lat-max 34.80 --lng-min 113.55 --lng-max 113.75 --keywords "医院"

  POI 分类清单
    datatiandi --action poitype
    datatiandi --action poitype --export db

  采集 POI 时请选择行政区、中心点或矩形范围。省略分类和搜索词时查询学校。
  --project-id 优先于 TIANDI_PROJECT_ID，POI 写入 gis_poi_td_<项目ID>。
  --types 传名称时按名称逐个搜索，传编码时搭配 --keywords。
  --output-geojson 可单独使用，也可搭配 --export geojson 指定文件名。
""",
    )
    parser.add_argument("--action", choices=("poitype", "poidata"), default="poidata", help="操作，默认 poidata")
    area = parser.add_mutually_exclusive_group()
    area.add_argument("--region", help="行政区名称或编码，例如郑州市中原区或 410102")
    area.add_argument(
        "--bounds", type=float, nargs=4, metavar=("WEST", "SOUTH", "EAST", "NORTH"),
        help="自定义矩形，依次为西侧经度、南侧纬度、东侧经度、北侧纬度",
    )
    parser.add_argument("--lat-min", type=float, help="兼容矩形参数，最小纬度")
    parser.add_argument("--lat-max", type=float, help="兼容矩形参数，最大纬度")
    parser.add_argument("--lng-min", type=float, help="兼容矩形参数，最小经度")
    parser.add_argument("--lng-max", type=float, help="兼容矩形参数，最大经度")
    grid = parser.add_mutually_exclusive_group()
    grid.add_argument("--grid-size", type=float, metavar="METERS", help="网格边长，单位米")
    grid.add_argument(
        "--grid-size-km", type=float, metavar="KM",
        help=f"网格边长，单位千米，区县默认 {DEFAULT_DISTRICT_GRID_SIZE_KM}，全国及矩形默认 {DEFAULT_GRID_SIZE_M / 1000:g}",
    )
    parser.add_argument("--lat", type=float, help=f"中心点纬度，默认 {DEFAULT_LAT}")
    parser.add_argument("--lng", type=float, help=f"中心点经度，默认 {DEFAULT_LNG}")
    parser.add_argument("--radius", type=int, help=f"搜索半径，单位米，默认 {DEFAULT_RADIUS_M}")
    parser.add_argument("--keywords", help="搜索词，all 或全部会逐项搜索分类清单")
    parser.add_argument("--types", type=_parse_types, help="分类名称或六位天地图编码，多项用逗号分隔")
    parser.add_argument(
        "--project-id", type=_parse_project_id,
        help="项目 ID，用于生成 gis_poi_td_<项目ID>，未传入时使用配置中的 TIANDI_PROJECT_ID",
    )
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--export", choices=("db", "geojson"), help="输出方式，POI 数据默认写入 PostgreSQL")
    output.add_argument(
        "--save-poi-to-db", "--save-to-db", dest="export", action="store_const", const="db",
        help="将 POI 数据或分类清单入库",
    )
    parser.add_argument(
        "--output-geojson", nargs="?", const="", metavar="FILE",
        help="保存为 GeoJSON，省略文件名时在 data/output 目录自动命名",
    )
    return parser


# 校验行政区、中心点或矩形三种查询范围，并统一网格单位。
def _query_options(parser, args):
    point = any(value is not None for value in (args.lat, args.lng, args.radius))
    legacy = (args.lng_min, args.lat_min, args.lng_max, args.lat_max)
    legacy_bounds = any(value is not None for value in legacy)
    if legacy_bounds and (args.bounds is not None or not all(value is not None for value in legacy)):
        parser.error("请使用 --bounds，或完整指定 --lat-min、--lat-max、--lng-min、--lng-max")
    bounds = legacy if legacy_bounds else args.bounds
    mode_count = sum((args.region is not None, point, bounds is not None))
    if args.action == "poidata" and mode_count == 0:
        parser.error('请用 --region 指定区县名称或编码，例如 410102，也可传入中心点或矩形范围')
    if mode_count > 1:
        parser.error("行政区、中心点和矩形范围只能选择一种")
    if args.region is not None and not args.region.strip():
        parser.error("--region 须提供名称或区划编码")
    if bounds is not None:
        west, south, east, north = bounds
        if not (-180 <= west < east <= 180 and -90 <= south < north <= 90):
            parser.error("矩形范围的经纬度无效，顺序为西、南、东、北")
    # 显式设置统一换算成米。省略参数时由采集范围决定默认边长。
    grid_size_m = args.grid_size if args.grid_size_km is None else args.grid_size_km * 1000
    if grid_size_m is not None and (point or not isfinite(grid_size_m) or grid_size_m <= 0):
        parser.error("网格边长用于行政区或矩形查询，须为大于 0 的有限值")
    if args.lat is not None and not -90 <= args.lat <= 90:
        parser.error("--lat 须在 -90 到 90 之间")
    if args.lng is not None and not -180 <= args.lng <= 180:
        parser.error("--lng 须在 -180 到 180 之间")
    if args.radius is not None and args.radius <= 0:
        parser.error("--radius 须为大于 0 的整数米")
    return point, bounds, grid_size_m


# 根据输出和范围参数执行 POI 采集或分类清单查询。
def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    output_file = args.output_geojson
    if args.export == "db" and output_file is not None:
        parser.error("数据库模式与 --output-geojson 只能选择一种")
    if args.export == "geojson" and output_file is None:
        output_file = ""
    if args.action == "poitype" and output_file is not None:
        parser.error("POI 分类清单支持终端查看或数据库输出")

    point, bounds, grid_size_m = _query_options(parser, args)
    keywords = (args.keywords or "").strip().strip("'\"").strip() or None
    codes = bool(args.types and args.types[0].isdecimal())
    if codes and keywords is None:
        parser.error("天地图按分类编码查询时需要同时提供 --keywords")
    if args.types and not codes and keywords is not None:
        parser.error("分类名称将作为搜索词，请在 --types 和 --keywords 中任选一个")
    logger = setup_logging()
    config = deepcopy(TIANDITU_CONFIG)
    try:
        if args.action == "poitype":
            types = get_poi_types(config["db_config"])
            _print_poi_types(types, "天地图")
            print("数据来源 {}，一级分类 {} 项".format(types.get("info", ""), len(types.get("types", []))))
            if types.get("status") != "1":
                return 1
            if args.export == "db":
                count = _save_poi_types_to_db(types, "tianditu", config["db_config"], config["type_table"])
                print(f"类型入库 {count} 条，表名 {config['type_table']}")
                return 0 if count > 0 else 1
            return 0

        config["save_to_db"] = output_file is None
        if args.project_id is not None:
            config["project_id"] = args.project_id
        elif args.region is not None:
            region_project_id = config.get("region_project_ids", {}).get(args.region.strip())
            if region_project_id:
                config["project_id"] = region_project_id
        if codes:
            config["data_types"] = ",".join(args.types)
        elif args.types:
            keywords = args.types
        if isinstance(keywords, str) and keywords.lower() in ("all", "全部"):
            keywords = _extract_tianditu_search_keywords(get_poi_types(config["db_config"]))
            if not keywords:
                raise ValueError("天地图分类清单未提供可用的搜索词")
        crawler = TiandituPOICrawler(config)
        if point:
            crawler.crawl_point(
                lat=args.lat, lng=args.lng, radius_m=args.radius, keywords=keywords, output_file=output_file,
            )
        elif bounds is not None:
            west, south, east, north = bounds
            crawler.crawl_bounds(
                south, north, west, east, keywords=keywords, output_file=output_file, grid_size_m=grid_size_m,
            )
        else:
            crawler.crawl_region(
                region_name=args.region, grid_size_m=grid_size_m,
                keywords=keywords, output_file=output_file,
            )
        logger.info("天地图采集完成")
        print("SUCCESS!")
        return 0
    except Exception as error:
        logger.exception("天地图采集失败")
        print(f"FAILED: {error}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
