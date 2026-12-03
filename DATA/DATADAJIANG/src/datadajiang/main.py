"""解析大疆采集命令行参数，启动查询并选择结果保存方式。"""
import argparse
import logging
from copy import deepcopy
from datetime import datetime

from .config import DEFAULT_GRID_SIZE_KM, DEFAULT_REGION, DJI_CONFIG, LOG_DIR
from .core.crawler import DJIFlySafeCrawler


# 配置按日期命名的采集日志，并返回本项目的记录器。
def setup_logging():
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger('DATADAJIANG')
    logger.setLevel(logging.INFO)
    logger.propagate = False
    filename = str(LOG_DIR / ('crawler_' + datetime.now().strftime('%Y%m%d') + '.log'))
    # 同一进程重复调用入口时复用当天的处理器，避免一条日志写入多次。
    if not any(isinstance(h, logging.FileHandler) and h.baseFilename == filename for h in logger.handlers):
        handler = logging.FileHandler(filename, encoding='utf-8')
        handler.setFormatter(logging.Formatter('%(asctime)s - %(levelname)s - %(message)s'))
        logger.addHandler(handler)
    return logger


# 将逗号分隔的限制级别名称或编码转换为接口使用的去重编码列表。
def _parse_levels(value):
    descriptions = DJI_CONFIG['level_descriptions']
    supported = {str(code): str(code) for code in descriptions}
    supported.update({name: str(code) for code, name in descriptions.items()})
    items = [item.strip() for item in value.split(',')]
    unknown = [item for item in items if item not in supported]
    if unknown:
        choices = '、'.join(f'{code} {name}' for code, name in descriptions.items())
        raise argparse.ArgumentTypeError(f'支持的飞行限制级别为 {choices}，多项用逗号分隔')
    return ','.join(dict.fromkeys(supported[item] for item in items))


# 定义行政区、中心点、自定义矩形和结果保存方式的命令行参数。
def build_parser():
    parser = argparse.ArgumentParser(description='大疆禁飞区数据采集')
    area = parser.add_mutually_exclusive_group()
    area.add_argument('--region', help=f'行政区名称或编码，如郑州市、中原区、410102，默认{DEFAULT_REGION}')
    area.add_argument(
        '--bounds', type=float, nargs=4, metavar=('WEST', 'SOUTH', 'EAST', 'NORTH'),
        help='自定义矩形范围，依次为西经度、南纬度、东经度、北纬度，单位为度',
    )
    parser.add_argument('--grid-size', type=float, help=f'区域网格边长，单位千米，默认{DEFAULT_GRID_SIZE_KM}')
    parser.add_argument('--lat', type=float, help='单点中心纬度')
    parser.add_argument('--lng', type=float, help='单点中心经度')
    parser.add_argument('--radius', type=float, help='单点搜索半径，单位米')
    parser.add_argument('--levels', type=_parse_levels, help='飞行限制级别编码或名称，多项用逗号分隔')
    parser.add_argument('--drone', help='无人机型号 slug')
    output = parser.add_mutually_exclusive_group()
    output.add_argument('--export', choices=('db', 'geojson'), help='输出方式，默认 db（数据库）')
    output.add_argument(
        '--save-dji-to-db', dest='export', action='store_const', const='db',
        help='将采集结果写入数据库',
    )
    output.add_argument(
        '--no-save-dji-to-db', dest='export', action='store_const', const='geojson',
        help=argparse.SUPPRESS,
    )
    parser.add_argument(
        '--output-geojson',
        nargs='?',
        const='',
        metavar='FILE',
        help='将结果保存为 GeoJSON，省略文件名时在项目 output 目录自动命名',
    )
    return parser


# 校验命令行参数并启动采集，成功返回 0，采集异常返回 1。
def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    point_query = any(value is not None for value in (args.lat, args.lng, args.radius))
    if point_query and (args.region is not None or args.bounds is not None):
        parser.error('--lat、--lng、--radius 不能与 --region 或 --bounds 同用')
    if point_query and args.grid_size is not None:
        parser.error('--grid-size 用于 --region 或 --bounds 的网格采集')
    if args.export == 'db' and args.output_geojson is not None:
        parser.error('--export db 与 --output-geojson 只能指定一个')

    output_file = args.output_geojson
    if args.export == 'geojson' and output_file is None:
        output_file = ''
    logger = setup_logging()
    config = deepcopy(DJI_CONFIG)
    config['save_to_db'] = output_file is None
    if args.levels is not None:
        config['params']['levels'] = args.levels
    try:
        crawler = DJIFlySafeCrawler(config)
        if args.drone:
            crawler.set_drone_model(args.drone)
        if point_query:
            crawler.crawl_point(
                lat=args.lat,
                lng=args.lng,
                radius=args.radius,
                output_file=output_file,
            )
        elif args.bounds is not None:
            crawler.crawl_bounds(*args.bounds, grid_size_km=args.grid_size, output_file=output_file)
        else:
            crawler.crawl_region(
                region_name=DEFAULT_REGION if args.region is None else args.region,
                grid_size_km=args.grid_size,
                output_file=output_file,
            )
        logger.info('大疆采集完成')
        print('SUCCESS!')
        return 0
    except Exception as exc:
        logger.exception('大疆采集失败')
        print('FAILED: {}'.format(exc))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
