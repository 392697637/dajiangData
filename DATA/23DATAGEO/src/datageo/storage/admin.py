"""定义省、市、县行政区划表并在同一事务内写入数据。"""

import psycopg2
from psycopg2 import sql
from psycopg2.extras import Json

from ..core.database import (
    CodedSpatialTable,
    database_transaction,
    get_postgis_schema,
    lock_storage,
    prepare_coded_table,
    write_coded_rows,
)
from ..processing.admin import ADMIN_LEVELS, AdminAreas, admin_name


PROVINCE_NAME_FIELD = "shengname"
CITY_NAME_FIELD = "shiname"
MUNICIPALITIES = {"11", "12", "31", "50"}
ADMIN_TABLES = {
    "province": CodedSpatialTable(
        schema="public",
        name="jc_sheng",
        code_field="shengcode",
        id_field="shengid",
        description="基础-省数据",
        columns=(
            (PROVINCE_NAME_FIELD, 24), ("shengid", 10), ("shengcode", 10), ("geom", None),
            ("wrj_sfky_table", 255), ("gis_dem_table", 255),
        ),
        managed_columns=("wrj_sfky_table", "gis_dem_table"),
        column_comments=(("gis_dem_table", "dem表"),),
    ),
    "city": CodedSpatialTable(
        schema="public",
        name="jc_shi",
        code_field="shicode",
        id_field="shiid",
        description="基础-市数据",
        columns=(
            ("shiid", 10), ("shicode", 10), (CITY_NAME_FIELD, 30), ("shengcode", 10),
            ("shengid", 10), ("shengname", 24), ("geom", None),
        ),
    ),
    "county": CodedSpatialTable(
        schema="public",
        name="jc_xian",
        code_field="xiancode",
        id_field="xianid",
        description="基础-县数据",
        columns=(
            ("xianid", 10), ("xiancode", 10), ("xianname", 24), ("shengcode", 10),
            ("shiid", 10), ("shicode", 10), ("shiname", 24), ("shengid", 10),
            ("shengname", 24), ("geom", None),
        ),
    ),
}


# 组装省表字段，也用于市、县记录引用上级省份。
def _province_fields(code, name):
    return {"shengcode": code, "shengid": "156" + code, PROVINCE_NAME_FIELD: name}


# 组装市表字段，也用于县记录引用上级地市。
def _city_fields(code, name):
    return {"shicode": code, "shiid": "156" + code if code else None, CITY_NAME_FIELD: name}


# 按区划级别组装入库记录和上级区划字段。
def _make_record(level, code, name, parent_names):
    if level == "province":
        return _province_fields(code, name)

    province_code = code[:2] + "0000"
    province_name = parent_names["province"].get(province_code)
    province = _province_fields(province_code, province_name)
    if level == "city":
        return {**_city_fields(code, name), **province}

    city_code = code[:4] + "00"
    city_name = parent_names["city"].get(city_code)
    if city_name is None and code[:2] in MUNICIPALITIES:
        city_code, city_name = province_code, province_name
    elif city_name is None and code[2:4] in {"00", "90"}:
        city_code = None

    return {
        "xiancode": code, "xianid": "156" + code, "xianname": name,
        **province, **_city_fields(city_code, city_name),
    }


# 上级区划名称优先取当次数据，地区提取包缺少上级面时使用现有表。
def _parent_names(cursor, areas):
    names = {}
    for level, name_field in (("province", PROVINCE_NAME_FIELD), ("city", CITY_NAME_FIELD)):
        definition = ADMIN_TABLES[level]
        cursor.execute(sql.SQL("SELECT {code}, {name} FROM {table} WHERE {name} IS NOT NULL ORDER BY gid").format(
            code=sql.Identifier(definition.code_field),
            name=sql.Identifier(name_field),
            table=sql.Identifier(definition.schema, definition.name),
        ))
        names[level] = dict(cursor.fetchall())
        for code, feature in areas[level].items():
            name = admin_name(feature)
            if name:
                names[level][code] = name
    return names


def prepare_admin_tables(cursor, postgis_schema):
    """创建现有业务使用的三张中国行政区划基础表。"""
    lock_storage(cursor, "datageo:public:admin")
    for definition in ADMIN_TABLES.values():
        prepare_coded_table(cursor, postgis_schema, definition)


# 完成采集后一次性提交建表和各级数据，失败时回滚数据库变更。
def save_admin_to_database(database, region, wanted_levels, collect):
    collected = AdminAreas()
    collect(collected)
    selected = [level for level, number in ADMIN_LEVELS.items()
                if not wanted_levels or level in wanted_levels or number in wanted_levels]
    counts = {level: len(collected.areas[level]) for level in selected}
    missing_codes = sum(collected.missing_codes[level] for level in selected)
    if not any(counts.values()):
        raise ValueError(f"{region} 没有带有效区划编码的所选行政区划面，缺少有效编码 {missing_codes} 条")

    try:
        with database_transaction(database) as cursor:
            postgis_schema = get_postgis_schema(cursor)
            prepare_admin_tables(cursor, postgis_schema)
            names = _parent_names(cursor, collected.areas)
            for level in selected:
                if not counts[level]:
                    continue
                records = {
                    code: {**_make_record(level, code, admin_name(feature), names), "geom": Json(feature["geometry"])}
                    for code, feature in collected.areas[level].items()
                }
                write_coded_rows(cursor, postgis_schema, ADMIN_TABLES[level], records)
    except psycopg2.Error as exc:
        raise RuntimeError(f"行政区划入库失败：{exc}") from exc

    totals = "，".join(f"{ADMIN_TABLES[level].schema}.{ADMIN_TABLES[level].name} {count} 条"
                     for level, count in counts.items())
    return f"{region} 行政区划写入或更新 {totals}，缺少有效编码 {missing_codes} 条"
