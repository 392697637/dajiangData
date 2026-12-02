"""高德命令行，仅加载本项目的配置与实现。"""
import argparse
import logging
from copy import deepcopy
from datetime import datetime

from .config import AMAP_CONFIG, LOG_DIR
from .core.crawler import AmapPOICrawler
from .core.poi_types import get_poi_types, _save_poi_types_to_db, _print_poi_types


def setup_logging():
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger('DATAGAODE')
    logger.setLevel(logging.INFO)
    logger.propagate = False
    filename = str(LOG_DIR / ('crawler_' + datetime.now().strftime('%Y%m%d') + '.log'))
    if not any(isinstance(h, logging.FileHandler) and h.baseFilename == filename for h in logger.handlers):
        handler = logging.FileHandler(filename, encoding='utf-8')
        handler.setFormatter(logging.Formatter('%(asctime)s - %(levelname)s - %(message)s'))
        logger.addHandler(handler)
    return logger


def _normalize_keywords(keywords):
    """
    标准化keywords参数：如果为 'all' 或 '全部'（支持带引号或前后空格），返回 None 以获取所有POI类型。
    """
    if keywords:
        # 去除前后空格和可能的引号
        normalized = keywords.strip().strip("'\"")
        # 判断是否为"全部"类型
        if normalized.lower() in ["all", "全部"]:
            return None
    return keywords


def build_parser():
    parser = argparse.ArgumentParser(description='高德 POI 数据采集')
    parser.add_argument('--action', choices=['poitype', 'poidata'], default='poidata', help='获取类型或数据，默认poidata')
    parser.add_argument('--region', help='区域中文名称，例如东昌府区、郑州市')
    parser.add_argument('--grid-size', type=float, help='网格边长，单位米，省/市/区县默认200000/100000/50000')
    parser.add_argument('--lat-min', type=float, help='矩形最小纬度')
    parser.add_argument('--lat-max', type=float, help='矩形最大纬度')
    parser.add_argument('--lng-min', type=float, help='矩形最小经度')
    parser.add_argument('--lng-max', type=float, help='矩形最大经度')
    parser.add_argument('--keywords', help='关键词，如学校；all/全部获取所有类型')
    parser.add_argument('--save-poi-to-db', '--save-to-db', dest='save_to_db', action='store_true', help='将POI类型列表入库；POI数据默认入库')
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    bounds = [args.lat_min, args.lat_max, args.lng_min, args.lng_max]
    if args.grid_size is not None and args.grid_size <= 0:
        parser.error('网格大小必须大于0')
    if args.action == 'poidata':
        if args.region and any(value is not None for value in bounds):
            parser.error('区域模式和矩形模式只能选择一种')
        if not args.region and not all(value is not None for value in bounds):
            parser.error('请指定 --region 或完整的 --lat-min/--lat-max/--lng-min/--lng-max')
        if not args.region and (args.lat_min >= args.lat_max or args.lng_min >= args.lng_max):
            parser.error('矩形最小坐标必须小于最大坐标')
    logger = setup_logging()
    config = deepcopy(AMAP_CONFIG)
    try:
        if args.action == 'poitype':
            types = get_poi_types(config['db_config'], config.get('api_key'))
            _print_poi_types(types, '高德')
            print('数据来源: {}；一级分类: {}'.format(types.get('info', ''), len(types.get('types', []))))
            if types.get('status') != '1':
                return 1
            if args.save_to_db:
                count = _save_poi_types_to_db(types, 'amap', config['db_config'], config['type_table'])
                print('类型入库: {} 条，表名: {}'.format(count, config['type_table']))
                return 0 if count > 0 else 1
            return 0
        keywords = _normalize_keywords(args.keywords)
        crawler = AmapPOICrawler(config)
        if args.region:
            crawler.crawl_region(region_name=args.region, grid_size_m=args.grid_size, keywords=keywords)
        else:
            crawler.crawl_bounds(lat_min=args.lat_min, lat_max=args.lat_max,
                                 lng_min=args.lng_min, lng_max=args.lng_max, keywords=keywords)
        logger.info('高德采集完成')
        print('SUCCESS!')
        return 0
    except Exception as exc:
        logger.exception('高德采集失败')
        print('FAILED: {}'.format(exc))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
