"""解析大疆采集命令行参数，初始化日志并启动单点或区域采集。"""
import argparse
import logging
from copy import deepcopy
from datetime import datetime

from .config import DJI_CONFIG, LOG_DIR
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


# 定义单点查询、区域分块、无人机型号与结果保存方式的命令行参数。
def build_parser():
    parser = argparse.ArgumentParser(description='大疆禁飞区数据采集')
    parser.add_argument('--region', help='区域名称，如河南省、郑州市、中国')
    parser.add_argument('--grid-size', type=float, default=1000, help='区域网格边长，单位千米，默认1000')
    parser.add_argument('--lat', type=float, help='单点中心纬度')
    parser.add_argument('--lng', type=float, help='单点中心经度')
    parser.add_argument('--radius', type=float, help='单点搜索半径，单位米')
    parser.add_argument('--drone', help='无人机型号 slug')
    output = parser.add_mutually_exclusive_group()
    output.add_argument(
        '--save-dji-to-db',
        action='store_true',
        help='将区域采集结果写入数据库',
    )
    output.add_argument(
        '--output-geojson',
        nargs='?',
        const='',
        metavar='FILE',
        help='将结果保存为 GeoJSON，省略文件名时在项目 output 目录自动命名',
    )
    # 旧命令同样走 GeoJSON 导出流程。
    output.add_argument(
        '--no-save-dji-to-db',
        dest='output_geojson',
        action='store_const',
        const='',
        help=argparse.SUPPRESS,
    )
    return parser


# 校验命令行参数并启动采集，成功返回 0，采集异常返回 1。
def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    # 区域模式按行政区分块，单点模式按中心和半径查询。入库开关用于区域模式。
    if args.region and any(value is not None for value in (args.lat, args.lng, args.radius)):
        parser.error('--region 与 --lat、--lng、--radius 对应不同查询模式')
    if not args.region and args.save_dji_to_db:
        parser.error('启用入库时请指定 --region')
    logger = setup_logging()
    # 每次调用复制项目配置，显式启用入库只影响本次采集。
    config = deepcopy(DJI_CONFIG)
    if args.save_dji_to_db:
        config['save_to_db'] = True
    try:
        crawler = DJIFlySafeCrawler(config)
        if args.drone:
            crawler.set_drone_model(args.drone)
        if args.region:
            crawler.crawl_region(
                region_name=args.region,
                grid_size_km=args.grid_size,
                output_file=args.output_geojson,
            )
        else:
            # 单点查询默认导出，空字符串表示使用自动文件名。
            crawler.crawl(
                lat=args.lat,
                lng=args.lng,
                radius=args.radius,
                output_file=args.output_geojson or '',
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
