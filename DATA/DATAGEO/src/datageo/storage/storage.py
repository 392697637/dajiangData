"""统一选择行政区划基础表或通用要素表的入库方式。"""

import re

import psycopg2
from psycopg2 import sql
from psycopg2.extras import Json

from ..core.database import database_transaction, get_postgis_schema, prepare_admin_tables, write_admin_rows
from . import features, jc_sheng, jc_shi, jc_xian


ADMIN_LEVELS = {
    "province": (jc_sheng, 4, 2),
    "city": (jc_shi, 5, 4),
    "county": (jc_xian, 6, 6),
}


# 兼容 OSM 的省级两位码、地市四位码和末尾补零的六位标准码。
def _normalize_code(value, digits):
    code = (value or "").strip()
    if re.fullmatch(r"[1-9][0-9]{5}", code) and code[digits:] == "0" * (6 - digits):
        return code
    if re.fullmatch(rf"[1-9][0-9]{{{digits - 1}}}", code):
        return code.ljust(6, "0")
    return None


class AdminAreas:
    """按行政级别和区划编码收集边界面及上级区划名称。"""

    # 初始化各级区划的记录和缺少区划编码的计数。
    def __init__(self):
        self.areas = {level: {} for level in ADMIN_LEVELS}
        self.missing_codes = {level: 0 for level in ADMIN_LEVELS}

    # 保留中国行政面，同一编码同时存在关系和路径时采用关系。
    def add(self, category, level, feature):
        properties = feature["properties"]
        if category != "polygon" or level not in self.areas or properties["country_code"] != "CN":
            return
        code = _normalize_code(properties["admin_code_cn"], ADMIN_LEVELS[level][2])
        if code is None:
            self.missing_codes[level] += 1
            return
        existing = self.areas[level].get(code)
        if existing is None or (existing["properties"]["osm_type"] == "way" and properties["osm_type"] == "relation"):
            self.areas[level][code] = feature


# 优先使用中文名称，源数据没有中文标签时使用原名。
def _name(feature):
    properties = feature["properties"]
    return properties["name_zh"] or properties["name"]


# 上级区划名称优先取当次数据，地区提取包缺少上级面时使用现有表。
def _parent_names(cursor, areas):
    names = {}
    for level in ("province", "city"):
        prefix = ADMIN_LEVELS[level][0].TABLE.prefix
        cursor.execute(sql.SQL("SELECT {}, {} FROM {} WHERE {} IS NOT NULL ORDER BY gid").format(
            sql.Identifier(f"{prefix}code"), sql.Identifier(f"{prefix}name"),
            sql.Identifier("public", f"jc_{prefix}"), sql.Identifier(f"{prefix}name"),
        ))
        names[level] = dict(cursor.fetchall())
        names[level].update((code, _name(feature)) for code, feature in areas[level].items() if _name(feature))
    return names


# 完成采集后一次性提交建表和各级数据，失败时回滚数据库变更。
def save_admin_to_database(database, region, wanted_levels, collect):
    collected = AdminAreas()
    collect(collected)
    selected = [level for level, (_, number, _) in ADMIN_LEVELS.items()
                if not wanted_levels or level in wanted_levels or number in wanted_levels]
    counts = {level: len(collected.areas[level]) for level in selected}
    missing_codes = sum(collected.missing_codes[level] for level in selected)
    if not any(counts.values()):
        raise ValueError(f"{region} 没有带有效区划编码的所选行政区划面，缺少有效编码 {missing_codes} 条")

    try:
        with database_transaction(database) as cursor:
            postgis_schema = get_postgis_schema(cursor)
            prepare_admin_tables(cursor, postgis_schema, [module.TABLE for module, _, _ in ADMIN_LEVELS.values()])
            names = _parent_names(cursor, collected.areas)
            for level in selected:
                if counts[level]:
                    module = ADMIN_LEVELS[level][0]
                    records = {
                        code: {**module.make_record(code, _name(feature), names), "geom": Json(feature["geometry"])}
                        for code, feature in collected.areas[level].items()
                    }
                    write_admin_rows(cursor, postgis_schema, module.TABLE, records)
    except psycopg2.Error as exc:
        raise RuntimeError(f"行政区划入库失败：{exc}") from exc

    totals = "，".join(f"public.{ADMIN_LEVELS[level][0].TABLE.name} {count} 条" for level, count in counts.items())
    return f"{region} 行政区划写入或更新 {totals}，缺少有效编码 {missing_codes} 条"


# 一次区域处理使用一个事务，失败时回滚本次区域的数据库写入。
def save_to_database(database, region, collect):
    schema = database["schema"]
    table = sql.Identifier(schema, "features")
    try:
        with database_transaction(database) as cursor:
            postgis_schema = features.prepare_table(cursor, schema, table)
            writer = features.PostGISWriter(cursor, table, postgis_schema, region)
            report = collect(writer)
            writer.flush()
    except psycopg2.Error as exc:
        raise RuntimeError(f"PostGIS 入库失败：{exc}") from exc

    return (f"PostGIS {schema}.features，区域 {region}，写入或更新 {writer.count} 条要素，"
            f"几何错误 {report['geometry_errors']}，缺少面的行政关系 {report['relations_without_area']}")
