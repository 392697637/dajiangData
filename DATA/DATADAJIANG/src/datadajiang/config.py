"""加载本机数据库连接，定义大疆接口、区域预设和禁飞区入库配置。"""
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


# 按系统环境变量、项目 .env、调用方默认值的优先级返回配置。
def _setting(name: str, default: str = "") -> str:
    local_value = _local_settings.get(name)
    return os.getenv(name, default if local_value is None else local_value)

DEFAULT_LAT = 34.72
DEFAULT_LNG = 113.62
DEFAULT_RADIUS = 50  # 单点查询半径，单位米
DEFAULT_REGION = "中国"
# 郑州、北京、珠三角和上海的抽样中，约 100 公里的矩形拆成四块后未补出新的 area_id。
# 全国采集默认用 100 公里控制请求量，网格连续覆盖与接口数据完整性需要分别验证。
DEFAULT_GRID_SIZE_KM = 100
TIMEOUT = 30

# 本机数据库连接在项目根目录的 .env 中填写，使用 DAJIANG_DB_* 对应字段。
DATABASE_CONFIG = {
    "host": _setting("DAJIANG_DB_HOST", "127.0.0.1"),
    "port": int(_setting("DAJIANG_DB_PORT", "5432")),
    "database": _setting("DAJIANG_DB_NAME", "wrj_ky"),
    "user": _setting("DAJIANG_DB_USER", "postgres"),
    "password": _setting("DAJIANG_DB_PASSWORD", ""),
}

# 从随软件包分发的 JSON 加载区域预设。
with (Path(__file__).parent / "data" / "regions.json").open(encoding="utf-8-sig") as region_file:
    REGION_CONFIG = json.load(region_file)

# 大疆接口、默认机型、飞行区筛选级别和入库表配置。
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
    "db_table": "wrj_jfq_dj",  # 禁飞区批量采集的目标表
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
