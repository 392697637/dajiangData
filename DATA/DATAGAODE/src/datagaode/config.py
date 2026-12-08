"""高德地图 POI 采集配置。"""
import json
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


# 优先使用系统环境变量，其次使用 .env，最后使用代码中的默认值。
def _setting(name: str, default: str = "") -> str:
    local_value = _local_settings.get(name)
    return os.getenv(name, default if local_value is None else local_value)

DEFAULT_LAT = 34.72
DEFAULT_LNG = 113.62
DEFAULT_RADIUS_M = 5000
# 区县默认目标网格边长为 3 公里，可用 --grid-size-km 或 --grid-size 覆盖。
DEFAULT_DISTRICT_GRID_SIZE_KM = 3
DEFAULT_GRID_SIZE_M = 100_000
DEFAULT_REQUEST_DELAY_SECONDS = 1.0
MAX_RADIUS_M = 50_000

# 本机数据库连接在项目根目录的 .env 中填写，使用 GAODE_DB_* 对应字段。
DATABASE_CONFIG = {
    "host": _setting("GAODE_DB_HOST", "127.0.0.1"),
    "port": int(_setting("GAODE_DB_PORT", "5432")),
    "database": _setting("GAODE_DB_NAME", "wrj_ky"),
    "user": _setting("GAODE_DB_USER", "postgres"),
    "password": _setting("GAODE_DB_PASSWORD", ""),
}

# 加载随软件包分发的行政区预设。
with (Path(__file__).parent / "data" / "regions.json").open(encoding="utf-8-sig") as region_file:
    REGION_CONFIG = json.load(region_file)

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
    # 默认查询的高德 POI 分类编码，可用 --types 覆盖。
    "poi_types": [
        "110000", "120000", "130000", "140000", "150000", "160000", "170000",
        "180000", "200000", "210000", "220000", "230000", "970000", "980000",
    ],
    # 请求参数配置
    "radius": DEFAULT_RADIUS_M,
    "page_size": 20,  # v3 每页返回数量
    "polygon_page_size": 25,  # v5 多边形搜索每页数量（最大25）
    "extensions": "all",  # 返回信息类型（base: 基础信息, all: 详细信息）
    "request_delay": DEFAULT_REQUEST_DELAY_SECONDS,  # 每次请求前等待的秒数
}
