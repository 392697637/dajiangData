"""数据库同步配置。"""
import os
from pathlib import Path

from dotenv import dotenv_values


ROOT_DIR = Path(__file__).resolve().parents[2]
if not (ROOT_DIR / "pyproject.toml").is_file():
    ROOT_DIR = Path.cwd()

LOG_DIR = ROOT_DIR / "logs"
_local_settings = dotenv_values(ROOT_DIR / ".env", encoding="utf-8-sig", interpolate=False)


def _setting(name: str, default: str = "") -> str:
    local_value = _local_settings.get(name)
    return os.getenv(name, default if local_value is None else local_value)


SOURCE_DB = {
    "host": _setting("SYNC_SOURCE_HOST", "127.0.0.1"),
    "port": int(_setting("SYNC_SOURCE_PORT", "5432")),
    "database": _setting("SYNC_SOURCE_DB", "postgres"),
    "user": _setting("SYNC_SOURCE_USER", "postgres"),
    "password": _setting("SYNC_SOURCE_PASSWORD", ""),
}

TARGET_DB = {
    "host": _setting("SYNC_TARGET_HOST", "127.0.0.1"),
    "port": int(_setting("SYNC_TARGET_PORT", "5432")),
    "database": _setting("SYNC_TARGET_DB", "postgres"),
    "user": _setting("SYNC_TARGET_USER", "postgres"),
    "password": _setting("SYNC_TARGET_PASSWORD", ""),
}

# Schemas used when SYNC_TABLES is empty.
SYNC_SCHEMAS = [
    "public",
]

# 表配置：同步表结构和数据。
# 说明：表同步使用 pg_dump --table，会保留主键、唯一约束、外键、普通索引、
# PostGIS 空间索引、字段默认值、触发器、表/字段注释等对象。
# 留空时同步 SYNC_SCHEMAS 下全部普通表。
# SYNC_TABLES = [
#     "public.jc_sheng",
#     "public.jc_shi",
#     "public.gis_poi_gd_410100",
# ]
SYNC_TABLES = [
    "public.bo_electric_fence",
    "public.bo_ground_ele",
]

# 函数配置：单独同步函数定义。
# 格式支持：
#   "public.fn_name"                  # 同步该名称下全部重载函数
#   "public.fn_name(integer, text)"   # 只同步指定参数签名
# 留空时同步 SYNC_SCHEMAS 下全部函数。
SYNC_FUNCTIONS = []

# 视图配置：单独同步普通视图定义。
# 格式示例：
#   "public.vw_name"
# 留空时同步 SYNC_SCHEMAS 下全部普通视图。
SYNC_VIEWS = []

# pg_dump/psql executable names or absolute paths.
PG_DUMP_BIN = os.getenv("PG_DUMP_BIN", "pg_dump")
PSQL_BIN = os.getenv("PSQL_BIN", "psql")

# Extra pg_dump options. Keep this list small and explicit.
PG_DUMP_EXTRA_ARGS = [
    "--no-owner",
    "--no-privileges",
]
