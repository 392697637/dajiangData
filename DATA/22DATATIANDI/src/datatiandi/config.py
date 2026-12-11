"""天地图 POI 采集配置。"""
import json
import os
from pathlib import Path

from dotenv import dotenv_values


# 源码运行时从项目根目录读取配置。目录中没有 pyproject.toml 时使用当前工作目录。
ROOT_DIR = Path(__file__).resolve().parents[2]
if not (ROOT_DIR / "pyproject.toml").is_file():
    ROOT_DIR = Path.cwd()

LOG_DIR = ROOT_DIR / "logs"
OUTPUT_DIR = ROOT_DIR / "data" / "output"
# 读取本项目的 .env，关闭变量插值以保留密码和 API Key 中的 ${...} 字样。
_local_settings = dotenv_values(ROOT_DIR / ".env", encoding="utf-8-sig", interpolate=False)


# 优先使用系统环境变量，其次使用 .env，最后使用代码中的默认值。
def _setting(name: str, default: str = "") -> str:
    local_value = _local_settings.get(name)
    return os.getenv(name, default if local_value is None else local_value)

DEFAULT_LAT = 34.72
DEFAULT_LNG = 113.62
DEFAULT_RADIUS_M = 5000
# 区县默认目标网格边长为 2 公里。命令行可用 --grid-size-km 或 --grid-size 覆盖。
DEFAULT_DISTRICT_GRID_SIZE_KM = 2
DEFAULT_GRID_SIZE_M = 100_000
# 未通过命令行传入项目 ID 时使用的默认项目，与历史查询 SQL 示例保持一致，可在 .env 中覆盖。
DEFAULT_PROJECT_ID = _setting("TIANDI_PROJECT_ID", "2c95908e958f3b75019593551f520126")
# 东昌府区使用独立的项目表。名称别名与 crawler 对行政区的兼容输入保持一致。
DONGCHANGFU_PROJECT_ID = "d10326d5a9894cd6b8b5bd365a103394"
REGION_PROJECT_IDS = {
    "371502": DONGCHANGFU_PROJECT_ID,
    "东昌府区": DONGCHANGFU_PROJECT_ID,
    "东昌区": DONGCHANGFU_PROJECT_ID,
    "聊城市东昌府区": DONGCHANGFU_PROJECT_ID,
    "聊城市东昌区": DONGCHANGFU_PROJECT_ID,
}

# 本机数据库连接在项目根目录的 .env 中填写，使用 TIANDI_DB_* 对应字段。
DATABASE_CONFIG = {
    "host": _setting("TIANDI_DB_HOST", "127.0.0.1"),
    "port": int(_setting("TIANDI_DB_PORT", "5432")),
    "database": _setting("TIANDI_DB_NAME", "wrj_ky"),
    "user": _setting("TIANDI_DB_USER", "postgres"),
    "password": _setting("TIANDI_DB_PASSWORD", ""),
}

# 加载随软件包分发的行政区预设。
with (Path(__file__).parent / "data" / "regions.json").open(encoding="utf-8-sig") as region_file:
    REGION_CONFIG = json.load(region_file)

# 天地图接口、搜索条件、分页参数和入库表配置。
TIANDITU_CONFIG = {
    # API端点配置
    "api_url": "https://api.tianditu.gov.cn/v2/search",
    # 输出配置
    "output_dir": str(OUTPUT_DIR),
    # POI数据直接入库配置
    "save_to_db": True,
    "project_id": DEFAULT_PROJECT_ID,
    "region_project_ids": REGION_PROJECT_IDS,
    "db_table": "gis_poi_td",  # 未配置项目 ID 时使用的兼容表名
    "type_table": "gis_poi_type_td",  # POI 分类清单表
    "db_config": DATABASE_CONFIG,
    # 在 .env 的 TIANDI_API_KEY 中填写天地图搜索服务 Key。
    "api_key": _setting("TIANDI_API_KEY"),
    # 区域分块配置
    "region_config": REGION_CONFIG,
    # POI 分类编码，多项以英文逗号分隔。
    "data_types": "",
    # 请求参数配置
    "level": 12,  # 地图级别（视野内搜索使用，1-18）
    "page_size": 100,  # 每页返回数量（最大300）
    "default_keyword": "学校",  # 天地图要求提供有效搜索词。
    "show": "2",  # 1: 基本信息, 2: 详细信息
    "request_delay": 0.2,  # 请求间隔（秒）
}
