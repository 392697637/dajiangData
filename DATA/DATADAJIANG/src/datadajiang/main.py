"""大疆命令行，仅加载本项目的配置与实现。"""
import argparse
import logging
from copy import deepcopy
from datetime import datetime

from .config import DJI_CONFIG, LOG_DIR
from .core.crawler import DJIFlySafeCrawler


def setup_logging():
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger('DATADAJIANG')
    logger.setLevel(logging.INFO)
    logger.propagate = False
    filename = str(LOG_DIR / ('crawler_' + datetime.now().strftime('%Y%m%d') + '.log'))
    if not any(isinstance(h, logging.FileHandler) and h.baseFilename == filename for h in logger.handlers):
        handler = logging.FileHandler(filename, encoding='utf-8')
        handler.setFormatter(logging.Formatter('%(asctime)s - %(levelname)s - %(message)s'))
        logger.addHandler(handler)
    return logger


def build_parser():
    parser = argparse.ArgumentParser(description='大疆禁飞区数据采集')
    parser.add_argument('--region', help='区域名称，如河南省、郑州市、中国')
    parser.add_argument('--grid-size', type=float, default=1000, help='区域网格边长，单位千米，默认1000')
    parser.add_argument('--lat', type=float, help='单点中心纬度')
    parser.add_argument('--lng', type=float, help='单点中心经度')
    parser.add_argument('--radius', type=float, help='单点搜索半径，单位米')
    parser.add_argument('--drone', help='无人机型号 slug')
    parser.add_argument('--save-dji-to-db', action='store_true', help='启用禁飞区入库')
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.grid_size <= 0 or (args.radius is not None and args.radius <= 0):
        parser.error('网格大小和半径必须大于0')
    logger = setup_logging()
    config = deepcopy(DJI_CONFIG)
    if args.save_dji_to_db:
        config['save_to_db'] = True
    try:
        crawler = DJIFlySafeCrawler(config)
        if crawler.save_to_db:
            crawler.ensure_db_connection()
        if args.drone:
            crawler.set_drone_model(args.drone)
        if args.region:
            crawler.crawl_region(region_name=args.region, grid_size_km=args.grid_size)
        else:
            crawler.crawl(lat=args.lat, lng=args.lng, radius=args.radius)
        logger.info('大疆采集完成')
        print('SUCCESS!')
        return 0
    except Exception as exc:
        logger.exception('大疆采集失败')
        print('FAILED: {}'.format(exc))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
