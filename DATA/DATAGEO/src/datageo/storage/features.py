"""定义通用 features 表及其批量写入规则。"""

from psycopg2 import sql
from psycopg2.extras import Json, execute_values

from ..core.coordinates import WGS84_SRID, postgis_geometry
from ..core.database import BATCH_SIZE, get_postgis_schema, lock_storage
from . import admin, building, landuse, railway, road, water


GEOMETRY_TYPES_BY_LAYER = {
    "admin": admin.GEOMETRY_TYPES,
    "building": building.GEOMETRY_TYPES,
    "road": road.GEOMETRY_TYPES,
    "railway": railway.GEOMETRY_TYPES,
    "water": water.GEOMETRY_TYPES,
    "landuse": landuse.GEOMETRY_TYPES,
}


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
        self.template = sql.SQL("(%s, %s, %s, %s, {}, %s)").format(
            postgis_geometry(postgis_schema),
        ).as_string(cursor)

    # 同批内按要素键保留最后一条，避免一次 INSERT 重复更新同一行。
    def add(self, category, layer, feature):
        properties = feature["properties"]
        # 行政区划使用级别作为入库图层名，仍按 admin 的几何规则处理。
        family = properties.get("layer", "admin")
        if category not in GEOMETRY_TYPES_BY_LAYER.get(family, ()):
            raise ValueError(f"{family} 图层不支持 {category} 几何类型")
        key = (category, layer, feature["id"])
        self.pending[key] = (self.region, *key, Json(feature["geometry"]), Json(properties))
        if len(self.pending) >= BATCH_SIZE:
            self.flush()

    # 将当前缓冲区写入同一事务，并记录写入或更新的条数。
    def flush(self):
        if self.pending:
            execute_values(self.cursor, self.upsert, list(self.pending.values()),
                           template=self.template, page_size=BATCH_SIZE)
            self.count += len(self.pending)
            self.pending.clear()


# 在首次入库时建立成果表和空间索引。
def prepare_table(cursor, schema, table):
    postgis_schema = get_postgis_schema(cursor)
    # 同一成果表的初始化与写入串行执行，避免并发首次建表或交叉更新。
    lock_storage(cursor, f"datageo:features:{schema}")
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
                geom {}(Geometry, {}) NOT NULL,
                properties jsonb NOT NULL,
                updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (region, geometry_type, layer, osm_id)
            )
        """).format(table, sql.Identifier(postgis_schema, "geometry"), sql.Literal(WGS84_SRID)))
        cursor.execute(sql.SQL("CREATE INDEX datageo_features_geom_gix ON {} USING gist (geom)").format(table))
    return postgis_schema
