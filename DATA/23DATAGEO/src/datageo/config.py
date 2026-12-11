"""读取 DATAGEO 的本机路径、下载和 PostgreSQL 设置。"""

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import dotenv_values


PROJECT_ROOT = Path(__file__).resolve().parents[2]
if not (PROJECT_ROOT / "pyproject.toml").is_file():
    PROJECT_ROOT = Path.cwd()


@dataclass(frozen=True)
class Settings:
    """当前命令使用的目录、数据源和可选的数据库连接。"""

    cache_dir: Path
    output_dir: Path
    index_url: str
    planet_url: str
    timeout: tuple[float, float]
    database: dict[str, str | int] | None = field(default=None, repr=False)


# 系统环境变量优先于项目 .env，相对目录均以项目根目录为基准。
def load_settings(save_to_db=False, database_schema=None):
    local = dotenv_values(PROJECT_ROOT / ".env", encoding="utf-8-sig", interpolate=False)

    # 允许系统变量覆盖本机文件的值，并保留显式设置的空密码。
    def setting(name, default=""):
        value = local.get(name)
        return os.getenv(name, default if value is None else value)

    timeout = float(os.getenv("DATAGEO_TIMEOUT", local.get("DATAGEO_TIMEOUT") or "60"))
    if not 0 < timeout < float("inf"):
        raise ValueError("DATAGEO_TIMEOUT 必须为正数")

    database = None
    if save_to_db:
        try:
            port = int(setting("DATAGEO_DB_PORT", "5432"))
        except ValueError as exc:
            raise ValueError("DATAGEO_DB_PORT 必须为 1 至 65535 的整数") from exc
        if not 1 <= port <= 65535:
            raise ValueError("DATAGEO_DB_PORT 必须为 1 至 65535 的整数")
        database = {
            "host": setting("DATAGEO_DB_HOST", "127.0.0.1"),
            "port": port,
            "dbname": setting("DATAGEO_DB_NAME"),
            "user": setting("DATAGEO_DB_USER"),
            "password": setting("DATAGEO_DB_PASSWORD"),
            "schema": database_schema or setting("DATAGEO_DB_SCHEMA", "datageo"),
        }
        if not database["dbname"].strip() or not database["user"].strip():
            raise ValueError("请在项目 .env 中填写 DATAGEO_DB_NAME 和 DATAGEO_DB_USER")
        schema = database["schema"]
        if not schema.strip() or "\0" in schema or len(schema.encode("utf-8")) > 63:
            raise ValueError("DATAGEO_DB_SCHEMA 必须使用 1 至 63 字节的有效 schema 名称")

    return Settings(
        cache_dir=PROJECT_ROOT / os.getenv("DATAGEO_CACHE_DIR", local.get("DATAGEO_CACHE_DIR") or "data/cache"),
        output_dir=PROJECT_ROOT / os.getenv("DATAGEO_OUTPUT_DIR", local.get("DATAGEO_OUTPUT_DIR") or "data/output"),
        index_url=os.getenv("DATAGEO_INDEX_URL", local.get("DATAGEO_INDEX_URL") or
                            "https://download.geofabrik.de/index-v1-nogeom.json"),
        planet_url=os.getenv("DATAGEO_PLANET_URL", local.get("DATAGEO_PLANET_URL") or
                             "https://planet.openstreetmap.org/pbf/planet-latest.osm.pbf"),
        timeout=(min(timeout, 10), timeout),
        database=database,
    )
