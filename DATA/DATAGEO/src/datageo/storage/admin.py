"""将中国行政区划面写入 public 下的省、市、县基础表。"""

import re
from contextlib import closing

import psycopg2
from psycopg2 import sql
from psycopg2.extras import Json, execute_values

from .postgis import BATCH_SIZE, get_postgis_schema


TABLE_LAYOUTS = {
    "province": ("sheng", 4, 2, (
        ("shengname", 24), ("shengid", 10), ("shengcode", 10), ("geom", None),
        ("wrj_sfky_table", 255), ("gis_dem_table", 255),
    )),
    "city": ("shi", 5, 4, (
        ("shiid", 10), ("shicode", 10), ("shiname", 30), ("shengcode", 10),
        ("shengid", 10), ("shengname", 24), ("geom", None),
    )),
    "county": ("xian", 6, 6, (
        ("xianid", 10), ("xiancode", 10), ("xianname", 24), ("shengcode", 10),
        ("shiid", 10), ("shicode", 10), ("shiname", 24), ("shengid", 10),
        ("shengname", 24), ("geom", None),
    )),
}
MUNICIPALITIES = {"11", "12", "31", "50"}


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
        self.areas = {level: {} for level in TABLE_LAYOUTS}
        self.missing_codes = {level: 0 for level in TABLE_LAYOUTS}

    # 保留中国行政面，同一编码同时存在关系和路径时采用关系。
    def add(self, category, level, feature):
        properties = feature["properties"]
        if category != "polygon" or level not in self.areas or properties["country_code"] != "CN":
            return
        code = _normalize_code(properties["admin_code_cn"], TABLE_LAYOUTS[level][2])
        if code is None:
            self.missing_codes[level] += 1
            return
        existing = self.areas[level].get(code)
        if existing is None or (existing["properties"]["osm_type"] == "way" and properties["osm_type"] == "relation"):
            self.areas[level][code] = feature


# 使用登录账号创建缺少的基础表，gid 的序列随表管理。
def _prepare_tables(cursor, postgis_schema):
    geometry_type = sql.Identifier(postgis_schema, "geometry")
    cursor.execute("SELECT pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended('datageo:public:admin', 0))")
    for level, (prefix, _, _, layout) in TABLE_LAYOUTS.items():
        table_name = f"jc_{prefix}"
        table = sql.Identifier("public", table_name)
        cursor.execute("SELECT pg_catalog.to_regclass(%s)", (f"public.{table_name}",))
        if cursor.fetchone()[0] is not None:
            continue
        columns = [sql.SQL("gid serial NOT NULL")]
        for name, length in layout:
            if length is None:
                field_type = sql.SQL("{}(Geometry)").format(geometry_type)
            else:
                field_type = sql.SQL("varchar({})").format(sql.Literal(length))
            columns.append(sql.SQL("{} {}").format(sql.Identifier(name), field_type))
        columns.append(sql.SQL("CONSTRAINT {} PRIMARY KEY (gid)").format(sql.Identifier(f"{table_name}_pkey")))
        cursor.execute(sql.SQL("CREATE TABLE {} ({})").format(table, sql.SQL(", ").join(columns)))
        cursor.execute(sql.SQL("CREATE INDEX {} ON {} USING gist (geom)").format(
            sql.Identifier(f"{table_name}_geom_idx"), table,
        ))
        description = {"province": "基础-省数据", "city": "基础-市数据", "county": "基础-县数据"}[level]
        cursor.execute(sql.SQL("COMMENT ON TABLE {} IS %s").format(table), (description,))
        if level == "province":
            cursor.execute("COMMENT ON COLUMN public.jc_sheng.gis_dem_table IS 'dem表'")


# 优先使用中文名称，源数据没有中文标签时使用原名。
def _name(feature):
    properties = feature["properties"]
    return properties["name_zh"] or properties["name"]


# 上级区划名称优先取当次数据，地区提取包缺少上级面时使用现有表。
def _parent_names(cursor, areas):
    names = {}
    for level in ("province", "city"):
        prefix = TABLE_LAYOUTS[level][0]
        cursor.execute(sql.SQL("SELECT {}, {} FROM {} WHERE {} IS NOT NULL ORDER BY gid").format(
            sql.Identifier(f"{prefix}code"), sql.Identifier(f"{prefix}name"),
            sql.Identifier("public", f"jc_{prefix}"), sql.Identifier(f"{prefix}name"),
        ))
        names[level] = dict(cursor.fetchall())
        names[level].update((code, _name(feature)) for code, feature in areas[level].items() if _name(feature))
    return names


# 组装每张表的业务字段。直辖市的县使用省级直辖市作为上级市。
def _row(level, code, feature, names):
    prefix = TABLE_LAYOUTS[level][0]
    record = {f"{prefix}code": code, f"{prefix}id": "156" + code,
              f"{prefix}name": _name(feature), "geom": Json(feature["geometry"])}
    if level != "province":
        province_code = code[:2] + "0000"
        province_name = names["province"].get(province_code)
        record.update(shengcode=province_code, shengid="156" + province_code, shengname=province_name)
    if level == "county":
        city_code = code[:4] + "00"
        city_name = names["city"].get(city_code)
        if city_name is None and code[:2] in MUNICIPALITIES:
            city_code, city_name = province_code, province_name
        elif city_name is None and code[2:4] in {"00", "90"}:
            city_code = None
        record.update(shicode=city_code, shiid="156" + city_code if city_code else None, shiname=city_name)
    return record


# 兼容用显式 gid 导入的旧表。只有存在新编码时才检查其自增序列。
def _align_gid_sequence(cursor, table, code_field, codes):
    cursor.execute(sql.SQL("SELECT DISTINCT {} FROM {} WHERE {} = ANY(%s)").format(
        code_field, table, code_field,
    ), (list(codes),))
    if len(cursor.fetchall()) == len(codes):
        return

    cursor.execute(sql.SQL("SELECT max(gid) FROM {}").format(table))
    largest_gid = cursor.fetchone()[0]
    if largest_gid is None:
        return

    cursor.execute("SELECT pg_catalog.pg_get_serial_sequence(%s, 'gid')::regclass", (table.as_string(cursor),))
    sequence = cursor.fetchone()[0]
    if sequence is None:
        # 部署导出的旧序列可能只在 gid 的默认值中引用，没有 OWNED BY 关联。
        cursor.execute("""
            SELECT seq.oid::regclass
            FROM pg_catalog.pg_attrdef AS def
            JOIN pg_catalog.pg_attribute AS col ON col.attrelid = def.adrelid AND col.attnum = def.adnum
            JOIN pg_catalog.pg_depend AS dep ON dep.classid = 'pg_attrdef'::regclass AND dep.objid = def.oid
            JOIN pg_catalog.pg_class AS seq ON dep.refclassid = 'pg_class'::regclass AND dep.refobjid = seq.oid
            WHERE def.adrelid = %s::regclass AND col.attname = 'gid' AND seq.relkind = 'S'
        """, (table.as_string(cursor),))
        result = cursor.fetchone()
        sequence = result[0] if result else None
    if sequence is not None:
        cursor.execute("SELECT pg_catalog.nextval(%s::regclass)", (sequence,))
        if cursor.fetchone()[0] < largest_gid:
            cursor.execute("SELECT pg_catalog.setval(%s::regclass, %s)", (sequence, largest_gid))


# 在同一批次里按行政编码更新已有记录，再插入缺少的记录。
def _write_areas(cursor, postgis_schema, level, areas, names):
    prefix, _, _, layout = TABLE_LAYOUTS[level]
    table = sql.Identifier("public", f"jc_{prefix}")
    code_field = f"{prefix}code"
    fields = [name for name, _ in layout if name not in {"wrj_sfky_table", "gis_dem_table"}]
    field_list = sql.SQL(", ").join(map(sql.Identifier, fields))
    assignments = []
    for field in fields:
        if field == code_field:
            continue
        identifier = sql.Identifier(field)
        value = sql.SQL("incoming.{}").format(identifier)
        if field != "geom":
            preferred = ("target", "incoming") if field == f"{prefix}id" else ("incoming", "target")
            value = sql.SQL("COALESCE({}, {})").format(*(sql.Identifier(alias, field) for alias in preferred))
        assignments.append(sql.SQL("{} = {}").format(identifier, value))

    statement = sql.SQL("""
        WITH incoming ({columns}) AS (VALUES %s),
        updated AS (
            UPDATE {table} AS target SET {assignments}
            FROM incoming WHERE target.{code} = incoming.{code}
        )
        INSERT INTO {table} ({columns})
        SELECT {columns} FROM incoming
        WHERE NOT EXISTS (SELECT 1 FROM {table} AS target WHERE target.{code} = incoming.{code})
    """).format(table=table, columns=field_list, code=sql.Identifier(code_field),
                assignments=sql.SQL(", ").join(assignments))
    geometry_value = sql.SQL("{}({}(%s::text), 4326)").format(
        sql.Identifier(postgis_schema, "st_setsrid"), sql.Identifier(postgis_schema, "st_geomfromgeojson"),
    )
    template = sql.SQL("({})").format(sql.SQL(", ").join(
        geometry_value if field == "geom" else sql.SQL("%s::text") for field in fields
    )).as_string(cursor)
    rows = [_row(level, code, feature, names) for code, feature in areas.items()]
    cursor.execute(sql.SQL("LOCK TABLE {} IN SHARE ROW EXCLUSIVE MODE").format(table))
    _align_gid_sequence(cursor, table, sql.Identifier(code_field), areas)
    execute_values(cursor, statement, [tuple(row[field] for field in fields) for row in rows],
                   template=template, page_size=BATCH_SIZE)


# 完成采集后一次性提交建表和各级数据，失败时回滚数据库变更。
def save_admin_to_database(database, region, wanted_levels, collect):
    collected = AdminAreas()
    collect(collected)
    selected = [level for level, (_, number, _, _) in TABLE_LAYOUTS.items()
                if not wanted_levels or level in wanted_levels or number in wanted_levels]
    counts = {level: len(collected.areas[level]) for level in selected}
    missing_codes = sum(collected.missing_codes[level] for level in selected)
    if not any(counts.values()):
        raise ValueError(f"{region} 没有带有效区划编码的所选行政区划面，缺少有效编码 {missing_codes} 条")

    connect_options = {key: value for key, value in database.items() if key != "schema"}
    try:
        with closing(psycopg2.connect(**connect_options, connect_timeout=10)) as connection:
            with connection, connection.cursor() as cursor:
                postgis_schema = get_postgis_schema(cursor)
                _prepare_tables(cursor, postgis_schema)
                names = _parent_names(cursor, collected.areas)
                for level in selected:
                    if counts[level]:
                        _write_areas(cursor, postgis_schema, level, collected.areas[level], names)
    except psycopg2.Error as exc:
        raise RuntimeError(f"行政区划入库失败：{exc}") from exc

    totals = "，".join(f"public.jc_{TABLE_LAYOUTS[level][0]} {counts[level]} 条" for level in selected)
    return f"{region} 行政区划写入或更新 {totals}，缺少有效编码 {missing_codes} 条"
