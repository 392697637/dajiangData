"""按批次将 DATAGEO 空间要素写入 PostgreSQL/PostGIS。"""

from contextlib import closing

import psycopg2
from psycopg2 import sql
from psycopg2.extras import Json, execute_values


BATCH_SIZE = 1000


class PostGISWriter:
    """以有界缓冲区批量写入同一地区的要素。"""

    # 为本次入库准备限定了 schema 的 SQL 语句。
    def __init__(self, cursor, table, postgis_schema, region):
        self.cursor = cursor
        self.region = region
        self.pending = {}
        self.count = 0
        self.upsert = sql.SQL("""
            INSERT INTO {} (region, geometry_type, layer, osm_id, geom, properties)
            VALUES %s
            ON CONFLICT (region, geometry_type, layer, osm_id) DO UPDATE
            SET geom = EXCLUDED.geom, properties = EXCLUDED.properties, updated_at = CURRENT_TIMESTAMP
        """).format(table)
        self.template = sql.SQL("(%s, %s, %s, %s, {}({}(%s::text), 4326), %s)").format(
            sql.Identifier(postgis_schema, "st_setsrid"),
            sql.Identifier(postgis_schema, "st_geomfromgeojson"),
        ).as_string(cursor)

    # 同批内按要素键保留最后一条，避免一次 INSERT 重复更新同一行。
    def add(self, category, layer, feature):
        key = (category, layer, feature["id"])
        self.pending[key] = (self.region, *key, Json(feature["geometry"]), Json(feature["properties"]))
        if len(self.pending) >= BATCH_SIZE:
            self.flush()

    # 将当前缓冲区写入同一事务，并记录写入或更新的条数。
    def flush(self):
        if self.pending:
            execute_values(self.cursor, self.upsert, list(self.pending.values()),
                           template=self.template, page_size=BATCH_SIZE)
            self.count += len(self.pending)
            self.pending.clear()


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


# 在首次入库时建立成果表和空间索引。
def prepare_table(cursor, schema, table):
    postgis_schema = get_postgis_schema(cursor)
    # 同一成果表的初始化与写入串行执行，避免并发首次建表或交叉更新。
    cursor.execute("SELECT pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended(%s, 0))",
                   (f"datageo:features:{schema}",))
    cursor.execute("SELECT pg_catalog.to_regclass(%s)", (table.as_string(cursor),))
    if cursor.fetchone()[0] is None:
        schema_identifier = sql.Identifier(schema)
        cursor.execute("SELECT pg_catalog.to_regnamespace(%s)", (schema_identifier.as_string(cursor),))
        if cursor.fetchone()[0] is None:
            cursor.execute(sql.SQL("CREATE SCHEMA {}").format(schema_identifier))
        cursor.execute(sql.SQL("""
            CREATE TABLE {} (
                region text NOT NULL,
                geometry_type text NOT NULL,
                layer text NOT NULL,
                osm_id text NOT NULL,
                geom {}(Geometry, 4326) NOT NULL,
                properties jsonb NOT NULL,
                updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (region, geometry_type, layer, osm_id)
            )
        """).format(table, sql.Identifier(postgis_schema, "geometry")))
        cursor.execute(sql.SQL("CREATE INDEX datageo_features_geom_gix ON {} USING gist (geom)").format(table))
    return postgis_schema


# 一次区域处理使用一个事务，失败时回滚本次区域的数据库写入。
def save_to_database(database, region, collect):
    connect_options = dict(database)
    schema = connect_options.pop("schema")
    table = sql.Identifier(schema, "features")
    try:
        with closing(psycopg2.connect(**connect_options, connect_timeout=10)) as connection:
            with connection, connection.cursor() as cursor:
                postgis_schema = prepare_table(cursor, schema, table)
                writer = PostGISWriter(cursor, table, postgis_schema, region)
                report = collect(writer)
                writer.flush()
    except psycopg2.Error as exc:
        raise RuntimeError(f"PostGIS 入库失败：{exc}") from exc

    return (f"PostGIS {schema}.features，区域 {region}，写入或更新 {writer.count} 条要素，"
            f"几何错误 {report['geometry_errors']}，缺少面的行政关系 {report['relations_without_area']}")
