"""天地图专用配置。环境变量 > 本目录 settings.local.json > 默认值。"""
import json
import os
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
LOG_DIR = ROOT_DIR / 'logs'
OUTPUT_DIR = ROOT_DIR / 'output'
_local_path = ROOT_DIR / 'settings.local.json'
LOCAL_SETTINGS = json.loads(_local_path.read_text(encoding='utf-8-sig')) if _local_path.exists() else {}
_database = LOCAL_SETTINGS.get('database', {})

DEFAULT_LAT = 34.72
DEFAULT_LNG = 113.62
DEFAULT_RADIUS = 50
TIMEOUT = 30

DATABASE_CONFIG = {
    'host': os.getenv('TIANDI_DB_HOST', _database.get('host', '127.0.0.1')),
    'port': int(os.getenv('TIANDI_DB_PORT', _database.get('port', 5432))),
    'database': os.getenv('TIANDI_DB_NAME', _database.get('database', 'wrj_ky')),
    'user': os.getenv('TIANDI_DB_USER', _database.get('user', 'postgres')),
    'password': os.getenv('TIANDI_DB_PASSWORD', _database.get('password', '')),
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
    "api_key": os.getenv("TIANDI_API_KEY", LOCAL_SETTINGS.get("api_key", "")),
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
