"""筛选中国省、市、县边界，并整理行政区划编码和名称。"""

import re

from .levels import CHINA_LEVELS


_CODE_DIGITS = {"province": 2, "city": 4, "county": 6}
ADMIN_LEVELS = {level: number for number, level in CHINA_LEVELS.items() if level in _CODE_DIGITS}
ADMIN_LEVEL_OPTIONS = set(ADMIN_LEVELS) | set(ADMIN_LEVELS.values())


# 将 OSM 的省级两位码、地市四位码和县级六位码统一为六位。
def _normalize_code(value, digits):
    code = (value or "").strip()
    if re.fullmatch(r"[1-9][0-9]{5}", code) and code[digits:] == "0" * (6 - digits):
        return code
    if re.fullmatch(rf"[1-9][0-9]{{{digits - 1}}}", code):
        return code.ljust(6, "0")
    return None


# 优先使用中文名称，源数据没有中文标签时使用原名。
def admin_name(feature):
    properties = feature["properties"]
    return properties["name_zh"] or properties["name"]


class AdminAreas:
    """按行政级别和区划编码收集边界面。"""

    # 初始化各级区划的记录和缺少有效编码的计数。
    def __init__(self):
        self.areas = {level: {} for level in ADMIN_LEVELS}
        self.missing_codes = dict.fromkeys(ADMIN_LEVELS, 0)

    # 同一编码同时存在关系和路径时采用关系。
    def add(self, category, level, feature):
        properties = feature["properties"]
        if category != "polygon" or level not in self.areas or properties["country_code"] != "CN":
            return
        code = _normalize_code(properties["admin_code_cn"], _CODE_DIGITS[level])
        if code is None:
            self.missing_codes[level] += 1
            return
        existing = self.areas[level].get(code)
        if existing is None or (existing["properties"].get("osm_type") == "way" and properties.get("osm_type") == "relation"):
            self.areas[level][code] = feature
