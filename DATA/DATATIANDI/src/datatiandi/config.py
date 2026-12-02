"""天地图 POI 采集配置。"""
import os
from pathlib import Path

from dotenv import dotenv_values


ROOT_DIR = Path(__file__).resolve().parents[2]
if not (ROOT_DIR / "pyproject.toml").is_file():
    ROOT_DIR = Path.cwd()

LOG_DIR = ROOT_DIR / "logs"
OUTPUT_DIR = ROOT_DIR / "output"
_local_settings = dotenv_values(ROOT_DIR / ".env", encoding="utf-8-sig", interpolate=False)


def _setting(name: str, default: str = "") -> str:
    local_value = _local_settings.get(name)
    return os.getenv(name, default if local_value is None else local_value)

DEFAULT_LAT = 34.72
DEFAULT_LNG = 113.62
DEFAULT_RADIUS = 50
TIMEOUT = 30

DATABASE_CONFIG = {
    "host": _setting("TIANDI_DB_HOST", "127.0.0.1"),
    "port": int(_setting("TIANDI_DB_PORT", "5432")),
    "database": _setting("TIANDI_DB_NAME", "wrj_ky"),
    "user": _setting("TIANDI_DB_USER", "postgres"),
    "password": _setting("TIANDI_DB_PASSWORD", ""),
}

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

TIANDITU_CONFIG = {
    # API端点配置
    "api_url": "https://api.tianditu.gov.cn/v2/search",
    # 输出配置
    "output_dir": str(OUTPUT_DIR),
    # POI数据直接入库配置
    "save_to_db": True,
    "db_table": "gis_poi_td",  # POI点数据表
    "type_table": "gis_poi_type_td",  # POI类型表
    "db_config": DATABASE_CONFIG,
    # API认证配置（需要在天地图开放平台申请，或通过环境变量 TIANDI_API_KEY 设置）
    "api_key": _setting("TIANDI_API_KEY"),
    # 区域分块配置
    "region_config": REGION_CONFIG,
    # POI数据分类（天地图分类编码/名称，多个用英文逗号分隔）
    "data_types": "",
    # 请求参数配置
    "level": 12,  # 地图级别（视野内搜索使用，1-18）
    "page_size": 100,  # 每页返回数量（最大300）
    "default_keyword": "POI",  # 无关键词时使用的默认搜索词
    "show": "2",  # 1: 基本信息, 2: 详细信息
    "request_delay": 0.2,  # 请求间隔（秒）
}
