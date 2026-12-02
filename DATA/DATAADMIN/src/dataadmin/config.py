"""读取 DATAADMIN 的本机路径和下载设置。"""

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import dotenv_values


PROJECT_ROOT = Path(__file__).resolve().parents[2]
if not (PROJECT_ROOT / "pyproject.toml").is_file():
    PROJECT_ROOT = Path.cwd()


@dataclass(frozen=True)
class Settings:
    """当前命令使用的目录、数据源和连接超时。"""

    cache_dir: Path
    output_dir: Path
    index_url: str
    planet_url: str
    timeout: tuple[float, float]


# 系统环境变量优先于项目 .env；相对目录均以项目根目录为基准。
def load_settings():
    local = dotenv_values(PROJECT_ROOT / ".env", encoding="utf-8-sig", interpolate=False)
    timeout = float(os.getenv("DATAADMIN_TIMEOUT", local.get("DATAADMIN_TIMEOUT") or "60"))
    if not 0 < timeout < float("inf"):
        raise ValueError("DATAADMIN_TIMEOUT 必须为正数")
    return Settings(
        cache_dir=PROJECT_ROOT / os.getenv("DATAADMIN_CACHE_DIR", local.get("DATAADMIN_CACHE_DIR") or "data/cache"),
        output_dir=PROJECT_ROOT / os.getenv("DATAADMIN_OUTPUT_DIR", local.get("DATAADMIN_OUTPUT_DIR") or "output"),
        index_url=os.getenv("DATAADMIN_INDEX_URL", local.get("DATAADMIN_INDEX_URL") or
                            "https://download.geofabrik.de/index-v1-nogeom.json"),
        planet_url=os.getenv("DATAADMIN_PLANET_URL", local.get("DATAADMIN_PLANET_URL") or
                             "https://planet.openstreetmap.org/pbf/planet-latest.osm.pbf"),
        timeout=(min(timeout, 10), timeout),
    )
