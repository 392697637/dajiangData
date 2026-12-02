"""大疆专用配置。环境变量 > 本目录 settings.local.json > 默认值。"""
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
    'host': os.getenv('DAJIANG_DB_HOST', _database.get('host', '127.0.0.1')),
    'port': int(os.getenv('DAJIANG_DB_PORT', _database.get('port', 5432))),
    'database': os.getenv('DAJIANG_DB_NAME', _database.get('database', 'wrj_ky')),
    'user': os.getenv('DAJIANG_DB_USER', _database.get('user', 'postgres')),
    'password': os.getenv('DAJIANG_DB_PASSWORD', _database.get('password', '')),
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

DJI_CONFIG = {
    # API端点配置
    "api_url": "https://flysafe-api.dji.com/api/qep/geo/feedback/areas/in_rectangle",
    "drones_api_url": "https://flysafe-api.dji.com/dji/drones",
    # 输出配置
    "output_dir": str(OUTPUT_DIR),
    # 数据库配置（用于获取区域边界和入库）
    "db_config": DATABASE_CONFIG,
    # 禁飞区数据入库配置
    "save_to_db": True,
    "db_table": "wrj_jfq_dj",  # 禁飞区数据表（已从 wrj_jfq_dj1 改为 wrj_jfq_dj）
    # 请求参数配置
    "params": {
        "default_drone": "dji-mavic-3",  # 默认无人机型号
        "zones_mode": "flysafe_website",  # 区域模式（固定值）
        "levels": "0,1,2,3,7,8,10",  # 禁飞区级别筛选
    },
    # 禁飞区级别说明（用于日志和结果展示）
    "level_descriptions": {
        0: "机场禁飞区",
        1: "机场限飞区",
        2: "国家级机场禁飞区",
        3: "临时限飞区",
        7: "干扰源区域",
        8: "军事管理区",
        10: "特殊管控区",
    },
    # 区域分块配置（用于大面积爬取）
    "region_config": REGION_CONFIG,
}
