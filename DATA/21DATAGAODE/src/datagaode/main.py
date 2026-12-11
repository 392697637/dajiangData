"""解析高德 POI 采集参数并启动查询或导出。"""

import argparse
from copy import deepcopy
from datetime import datetime
import logging
from math import isfinite
import re

from .config import (
    AMAP_CONFIG, DEFAULT_DISTRICT_GRID_SIZE_KM, DEFAULT_GRID_SIZE_M, DEFAULT_LAT, DEFAULT_LNG,
    DEFAULT_RADIUS_M, LOG_DIR, MAX_RADIUS_M,
)
from .core.crawler import AmapPOICrawler
from .core.poi_types import _print_poi_types, _save_poi_types_to_db, get_poi_types


# 配置按日期保存的采集日志，并复用已有的日志处理器。
def setup_logging():
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("DATAGAODE")
    logger.setLevel(logging.INFO)
    logger.propagate = False
    filename = str(LOG_DIR / f"crawler_{datetime.now():%Y%m%d}.log")
    if not any(isinstance(h, logging.FileHandler) and h.baseFilename == filename for h in logger.handlers):
        handler = logging.FileHandler(filename, encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s - %(levelname)s - %(message)s"))
        logger.addHandler(handler)
    return logger


# 将 all 或“全部”以及空字符串视为省略关键词。
def _normalize_keywords(keywords):
    value = (keywords or "").strip()
    if value.strip("'\"").strip().lower() in ("", "all", "全部"):
        return None
    return value


# 解析高德六位分类编码，支持逗号、中文逗号或竖线分隔。
def _parse_types(value):
    codes = [code.strip() for code in re.split("[,，|]", value)]
    if any(re.fullmatch("[0-9]{6}", code) is None for code in codes):
        raise argparse.ArgumentTypeError("POI 分类编码须为六位数字，多项可用逗号分隔")
    return list(dict.fromkeys(codes))


# 定义查询范围、POI 筛选和输出方式，并提供可直接运行的示例。
def build_parser():
    parser = argparse.ArgumentParser(
        description="高德 POI 数据采集",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""调用示例（每条命令独立运行）

  按区县采集
    datagaode --region "聊城市东昌府区"
    datagaode --region "郑州市中原区" --keywords "学校"
    datagaode --region 410102 --types 090000 --export geojson
    datagaode --region 410102 --grid-size-km 1 --types 141200 --output-geojson "中原区学校.geojson"

  按市、省或全国采集
    datagaode --region "郑州市" --types 090000 --export geojson
    datagaode --region "河南省" --grid-size-km 10 --keywords "学校"
    datagaode --region "中国" --types "141200,090000" --export db

  按中心点和半径查询
    datagaode --lat 34.72 --lng 113.62 --radius 5000 --types 090000 --export geojson
    datagaode --lat 34.72 --lng 113.62 --radius 1000 --keywords "学校"

  按自定义矩形查询
    datagaode --bounds 113.56 34.70 113.66 34.78 --grid-size-km 2 --types 141200 --export geojson
    datagaode --lat-min 34.65 --lat-max 34.80 --lng-min 113.55 --lng-max 113.75 --keywords "医院"

  POI 分类清单
    datagaode --action poitype
    datagaode --action poitype --export db

  采集 POI 时请选择行政区、中心点或矩形范围。区县可使用全名或编码。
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
    parser.add_argument("--radius", type=int, help=f"搜索半径，单位米，默认 {DEFAULT_RADIUS_M}，最大 {MAX_RADIUS_M}")
    parser.add_argument("--keywords", help="一个 POI 搜索关键词，all 或全部表示省略关键词")
    parser.add_argument("--types", type=_parse_types, metavar="CODES", help="高德六位 POI 分类编码，多项用逗号分隔")
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--export", choices=("db", "geojson"), help="输出方式，POI 数据默认入库")
    output.add_argument(
        "--save-poi-to-db", "--save-to-db", dest="export", action="store_const", const="db",
        help="将 POI 数据或分类清单入库",
    )
    parser.add_argument(
        "--output-geojson", nargs="?", const="", metavar="FILE",
        help="保存为 GeoJSON，省略文件名时在 output 目录自动命名",
    )
    return parser


# 验证和归一化三种查询范围，以及旧的四个矩形边界参数。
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
    grid_size_m = args.grid_size if args.grid_size_km is None else args.grid_size_km * 1000
    if grid_size_m is not None:
        if point or not isfinite(grid_size_m) or grid_size_m <= 0:
            parser.error("网格边长用于行政区或矩形查询，须为大于 0 的有限值")
    if args.lat is not None and not -90 <= args.lat <= 90:
        parser.error("--lat 须在 -90 到 90 之间")
    if args.lng is not None and not -180 <= args.lng <= 180:
        parser.error("--lng 须在 -180 到 180 之间")
    if args.radius is not None and not 0 < args.radius <= MAX_RADIUS_M:
        parser.error(f"--radius 须在 1 到 {MAX_RADIUS_M} 之间")
    return point, bounds, grid_size_m


# 应用查询和输出参数，运行 POI 搜索或分类清单操作。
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
    logger = setup_logging()
    config = deepcopy(AMAP_CONFIG)
    try:
        if args.action == "poitype":
            types = get_poi_types(config["db_config"], config.get("api_key"))
            _print_poi_types(types, "高德")
            print("数据来源: {}，一级分类: {}".format(types.get("info", ""), len(types.get("types", []))))
            if types.get("status") != "1":
                return 1
            if args.export == "db":
                count = _save_poi_types_to_db(types, "amap", config["db_config"], config["type_table"])
                print(f"类型入库 {count} 条，表名 {config['type_table']}")
                return 0 if count > 0 else 1
            return 0

        config["save_to_db"] = output_file is None
        if args.types is not None:
            config["poi_types"] = args.types
        keywords = _normalize_keywords(args.keywords)
        crawler = AmapPOICrawler(config)
        if point:
            crawler.crawl(lat=args.lat, lng=args.lng, radius=args.radius, keywords=keywords, output_file=output_file)
        elif bounds is not None:
            west, south, east, north = bounds
            crawler.crawl_bounds(
                south, north, west, east, keywords=keywords, output_file=output_file, grid_size_m=grid_size_m,
            )
        else:
            crawler.crawl_region(
                region_name=args.region,
                grid_size_m=grid_size_m, keywords=keywords, output_file=output_file,
            )
        logger.info("高德采集完成")
        print("SUCCESS!")
        return 0
    except Exception as error:
        logger.exception("高德采集失败")
        print(f"FAILED: {error}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
