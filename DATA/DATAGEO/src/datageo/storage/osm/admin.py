"""建立省、市、县行政区划表并在同一事务内写入数据。"""

import psycopg2
from psycopg2 import sql
from psycopg2.extras import Json

from ...core.database import (
    database_transaction,
    get_postgis_schema,
    lock_storage,
    prepare_coded_table,
    write_coded_rows,
)
from ...processing.admin import ADMIN_LEVELS, AdminAreas, admin_name
from . import jc_sheng, jc_shi, jc_xian


ADMIN_TABLES = {
    "province": jc_sheng,
    "city": jc_shi,
    "county": jc_xian,
}


# 上级区划名称优先取当次数据，地区提取包缺少上级面时使用现有表。
def _parent_names(cursor, areas):
    names = {}
    for level in ("province", "city"):
        module = ADMIN_TABLES[level]
        definition = module.TABLE
        cursor.execute(sql.SQL("SELECT {code}, {name} FROM {table} WHERE {name} IS NOT NULL ORDER BY gid").format(
            code=sql.Identifier(definition.code_field),
            name=sql.Identifier(module.NAME_FIELD),
            table=sql.Identifier(definition.schema, definition.name),
        ))
        names[level] = dict(cursor.fetchall())
        for code, feature in areas[level].items():
            name = admin_name(feature)
            if name:
                names[level][code] = name
    return names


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
            lock_storage(cursor, "datageo:public:admin")
            for module in ADMIN_TABLES.values():
                prepare_coded_table(cursor, postgis_schema, module.TABLE)
            names = _parent_names(cursor, collected.areas)
            for level in selected:
                if not counts[level]:
                    continue
                module = ADMIN_TABLES[level]
                records = {
                    code: {**module.make_record(code, admin_name(feature), names), "geom": Json(feature["geometry"])}
                    for code, feature in collected.areas[level].items()
                }
                write_coded_rows(cursor, postgis_schema, module.TABLE, records)
    except psycopg2.Error as exc:
        raise RuntimeError(f"行政区划入库失败：{exc}") from exc

    totals = "，".join(f"{ADMIN_TABLES[level].TABLE.schema}.{ADMIN_TABLES[level].TABLE.name} {count} 条"
                     for level, count in counts.items())
    return f"{region} 行政区划写入或更新 {totals}，缺少有效编码 {missing_codes} 条"
