"""高德地图 POI 采集配置。"""
import os
from pathlib import Path

from dotenv import dotenv_values


# 源码运行时从项目根目录读取配置。目录中没有 pyproject.toml 时使用当前工作目录。
ROOT_DIR = Path(__file__).resolve().parents[2]
if not (ROOT_DIR / "pyproject.toml").is_file():
    ROOT_DIR = Path.cwd()

LOG_DIR = ROOT_DIR / "logs"
OUTPUT_DIR = ROOT_DIR / "output"
# 读取本项目的 .env，关闭变量插值以保留密码和 API Key 中的 ${...} 字样。
_local_settings = dotenv_values(ROOT_DIR / ".env", encoding="utf-8-sig", interpolate=False)


def _setting(name: str, default: str = "") -> str:
    # 优先使用系统环境变量，其次使用 .env，最后使用代码中的默认值。
    local_value = _local_settings.get(name)
    return os.getenv(name, default if local_value is None else local_value)

DEFAULT_LAT = 34.72
DEFAULT_LNG = 113.62
DEFAULT_RADIUS = 50
TIMEOUT = 30

# 本机数据库连接在项目根目录的 .env 中填写，使用 GAODE_DB_* 对应字段。
DATABASE_CONFIG = {
    "host": _setting("GAODE_DB_HOST", "127.0.0.1"),
    "port": int(_setting("GAODE_DB_PORT", "5432")),
    "database": _setting("GAODE_DB_NAME", "wrj_ky"),
    "user": _setting("GAODE_DB_USER", "postgres"),
    "password": _setting("GAODE_DB_PASSWORD", ""),
}

# 区域边界查询不到匹配记录时，从这里查找预设范围。
REGION_CONFIG = {
    "china": {
        "name": "中国",
        "lat_min": 18.0,
        "lat_max": 54.0,
        "lng_min": 73.0,
        "lng_max": 135.0,
        "grid_size_km": 1000,
    },
}

# 高德接口、POI 分类编码、分页参数和入库表配置。
AMAP_CONFIG = {
    # API端点配置
    "around_api_url": "https://restapi.amap.com/v3/place/around",
    "polygon_api_url": "https://restapi.amap.com/v5/place/polygon",
    # 输出配置
    "output_dir": str(OUTPUT_DIR),
    # POI数据直接入库配置
    "save_to_db": True,
    "db_table": "gis_poi_gd",  # 矩形采集的默认表，行政区采集按行政代码分表
    "type_table": "gis_poi_type_gd",  # POI 分类清单表
    "db_config": DATABASE_CONFIG,
    # 在 .env 的 GAODE_API_KEY 中填写高德 Web 服务 Key。
    "api_key": _setting("GAODE_API_KEY"),
    # 区域分块配置
    "region_config": REGION_CONFIG,
    # POI类型配置（高德POI分类码）
    "poi_types": [
        "110000",  # 交通设施服务
        "120000",  # 金融保险服务
        "130000",  # 科教文化服务
        "140000",  # 体育休闲服务
        "150000",  # 医疗保健服务
        "160000",  # 住宿服务
        "170000",  # 餐饮服务
        "180000",  # 购物服务
        "200000",  # 商务住宅
        "210000",  # 地名地址信息
        "220000",  # 公共设施
        "230000",  # 行政区域
        "970000",  # 风景名胜
        "980000",  # 商务大厦
    ],
    # 请求参数配置
    "radius": 5000,  # 周边搜索半径（米）
    "page_size": 20,  # v3 每页返回数量
    "polygon_page_size": 25,  # v5 多边形搜索每页数量（最大25）
    "extensions": "all",  # 返回信息类型（base: 基础信息, all: 详细信息）
    "request_delay": 0.2,  # 请求间隔（秒），避免限流
}
