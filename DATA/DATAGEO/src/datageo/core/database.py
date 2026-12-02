"""管理 PostgreSQL 事务、空间类型和通用的批量写入操作。"""

from contextlib import closing, contextmanager
from dataclasses import dataclass

import psycopg2
from psycopg2 import sql
from psycopg2.extras import execute_values

from .coordinates import postgis_geometry


BATCH_SIZE = 1000


@dataclass(frozen=True)
class AdminTable:
    """记录表名、字段长度和由业务侧维护的字段。"""

    prefix: str
    description: str
    columns: tuple[tuple[str, int | None], ...]
    managed_columns: tuple[str, ...] = ()
    column_comments: tuple[tuple[str, str], ...] = ()

    # 根据区划级别的前缀得到表名。
    @property
    def name(self):
        return f"jc_{self.prefix}"


# 提供一次完整的数据库事务，退出时关闭连接。
@contextmanager
def database_transaction(database):
    options = {key: value for key, value in database.items() if key != "schema"}
    with closing(psycopg2.connect(**options, connect_timeout=10)) as connection:
        with connection, connection.cursor() as cursor:
            yield cursor


# 在事务结束前串行化同一批表的初始化和写入。
def lock_storage(cursor, name):
    cursor.execute("SELECT pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended(%s, 0))", (name,))


# 获取 PostGIS 扩展所在 schema，供入库语句引用空间类型和函数。
def get_postgis_schema(cursor):
    cursor.execute("""
        SELECT ns.nspname
        FROM pg_catalog.pg_extension AS ext
        JOIN pg_catalog.pg_namespace AS ns ON ns.oid = ext.extnamespace
        WHERE ext.extname = 'postgis'
    """)
    extension = cursor.fetchone()
    if extension is None:
        raise ValueError("目标数据库需要先启用 PostGIS 扩展：CREATE EXTENSION postgis;")
    return extension[0]


# 使用登录账号创建缺少的基础表，gid 的序列随表管理。
def prepare_admin_tables(cursor, postgis_schema, tables):
    geometry_type = sql.Identifier(postgis_schema, "geometry")
    lock_storage(cursor, "datageo:public:admin")
    for definition in tables:
        table_name = definition.name
        table = sql.Identifier("public", table_name)
        cursor.execute("SELECT pg_catalog.to_regclass(%s)", (f"public.{table_name}",))
        if cursor.fetchone()[0] is not None:
            continue
        columns = [sql.SQL("gid serial NOT NULL")]
        for name, length in definition.columns:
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
        cursor.execute(sql.SQL("COMMENT ON TABLE {} IS %s").format(table), (definition.description,))
        for column, comment in definition.column_comments:
            cursor.execute(sql.SQL("COMMENT ON COLUMN {} IS %s").format(
                sql.Identifier("public", table_name, column),
            ), (comment,))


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
def write_admin_rows(cursor, postgis_schema, definition, records):
    table = sql.Identifier("public", definition.name)
    code_field = f"{definition.prefix}code"
    id_field = f"{definition.prefix}id"
    fields = [name for name, _ in definition.columns if name not in definition.managed_columns]
    field_list = sql.SQL(", ").join(map(sql.Identifier, fields))
    assignments = []
    for field in fields:
        if field == code_field:
            continue
        identifier = sql.Identifier(field)
        value = sql.SQL("incoming.{}").format(identifier)
        if field != "geom":
            preferred = ("target", "incoming") if field == id_field else ("incoming", "target")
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
    geometry_value = postgis_geometry(postgis_schema)
    template = sql.SQL("({})").format(sql.SQL(", ").join(
        geometry_value if field == "geom" else sql.SQL("%s::text") for field in fields
    )).as_string(cursor)
    cursor.execute(sql.SQL("LOCK TABLE {} IN SHARE ROW EXCLUSIVE MODE").format(table))
    _align_gid_sequence(cursor, table, sql.Identifier(code_field), records)
    execute_values(cursor, statement, [tuple(record[field] for field in fields) for record in records.values()],
                   template=template, page_size=BATCH_SIZE)
