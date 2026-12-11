"""读取 DATASHP 的本机输出目录、编码和坐标系设置。"""

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import dotenv_values

from .core.coordinates import CRS_OPTIONS


PROJECT_ROOT = Path(__file__).resolve().parents[2]
if not (PROJECT_ROOT / "pyproject.toml").is_file():
    PROJECT_ROOT = Path.cwd()


@dataclass(frozen=True)
class Settings:
    """当前命令使用的输出目录和写出参数。"""

    output_dir: Path
    encoding: str
    crs: str
    max_text_bytes: int


# 系统环境变量优先于项目 .env，相对目录均以项目根目录为基准。
def load_settings(crs=None, encoding=None):
    local = dotenv_values(PROJECT_ROOT / ".env", encoding="utf-8-sig", interpolate=False)

    def setting(name, default=""):
        value = local.get(name)
        return os.getenv(name, default if value is None else value)

    selected_crs = (crs or setting("DATASHP_CRS", "wgs84")).lower()
    if selected_crs not in CRS_OPTIONS:
        raise ValueError(f"DATASHP_CRS 仅支持 {', '.join(CRS_OPTIONS)}")

    selected_encoding = (encoding or setting("DATASHP_ENCODING", "utf-8")).lower()
    if selected_encoding not in ("utf-8", "gbk"):
        raise ValueError("DATASHP_ENCODING 仅支持 utf-8 或 gbk")

    max_bytes = int(setting("DATASHP_MAX_TEXT_BYTES", "254"))
    if not 1 <= max_bytes <= 254:
        raise ValueError("DATASHP_MAX_TEXT_BYTES 必须在 1 至 254 之间")

    return Settings(
        output_dir=PROJECT_ROOT / setting("DATASHP_OUTPUT_DIR", "data/output"),
        encoding=selected_encoding,
        crs=selected_crs,
        max_text_bytes=max_bytes,
    )
