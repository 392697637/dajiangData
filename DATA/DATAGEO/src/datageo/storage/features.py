"""定义通用 features 表及其批量写入规则。"""

from psycopg2 import sql
from psycopg2.extras import Json, execute_values

from ..core.coordinates import WGS84_SRID, postgis_geometry
from ..core.database import BATCH_SIZE, get_postgis_schema, lock_storage
from . import GEOMETRY_TYPES_BY_LAYER


class PostGISWriter:
    """以有界缓冲区批量写入同一地区的要素。"""

    # 为本次入库准备限定了 schema 的 SQL 语句。
    def __init__(self, cursor, table, postgis_schema, region, source=None):
        self.cursor = cursor
        self.region = region
        self.pending = {}
        self.count = 0
        geometry = postgis_geometry(postgis_schema)
        self.source_layer = source["layer"] if source is not None else None
        self.source_values = ()
        keys = sql.SQL("region, geometry_type, layer, osm_id")
        extra_columns = extra_updates = sql.SQL("")
        template = sql.SQL("(%s, %s, %s, %s, {}, %s)").format(geometry)
        if source is not None:
            self.source_values = (source["source_id"], source["source_url"], source["attribution"], source["license"])
            keys = sql.SQL("region, geometry_type, layer, feature_id, source_id")
            extra_columns = sql.SQL(", source_url, attribution, license")
            extra_updates = sql.SQL("""
                , source_url = EXCLUDED.source_url, attribution = EXCLUDED.attribution, license = EXCLUDED.license
            """)
            template = sql.SQL("(%s, %s, %s, %s, %s, %s, %s, %s, {}, %s)").format(geometry)
        self.upsert = sql.SQL("""
            INSERT INTO {table} ({keys}{extra}, geom, properties)
            VALUES %s
            ON CONFLICT ({keys}) DO UPDATE
            SET geom = EXCLUDED.geom, properties = EXCLUDED.properties, updated_at = CURRENT_TIMESTAMP{updates}
        """).format(table=table, keys=keys, extra=extra_columns, updates=extra_updates)
        self.template = template.as_string(cursor)

    # 同批内按要素键保留最后一条，避免一次 INSERT 重复更新同一行。
    def add(self, category, layer, feature):
        properties = feature["properties"]
        # 行政区划使用级别作为入库图层名，仍按 admin 的几何规则处理。
        family = self.source_layer or properties.get("layer", "admin")
        if category not in GEOMETRY_TYPES_BY_LAYER.get(family, ()):
            raise ValueError(f"{family} 图层不支持 {category} 几何类型")
        key = (category, layer, feature["id"])
        self.pending[key] = (self.region, *key, *self.source_values, Json(feature["geometry"]), Json(properties))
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
def prepare_table(cursor, schema, table, *, source_aware=False):
    postgis_schema = get_postgis_schema(cursor)
    # 同一成果表的初始化与写入串行执行，避免并发首次建表或交叉更新。
    lock_storage(cursor, f"datageo:features:{schema}")
    cursor.execute("SELECT pg_catalog.to_regclass(%s)", (table.as_string(cursor),))
    if cursor.fetchone()[0] is None:
        schema_identifier = sql.Identifier(schema)
        cursor.execute("SELECT pg_catalog.to_regnamespace(%s)", (schema_identifier.as_string(cursor),))
        if cursor.fetchone()[0] is None:
            cursor.execute(sql.SQL("CREATE SCHEMA {}").format(schema_identifier))
        source_fields = sql.SQL("osm_id text NOT NULL,")
        key_fields = sql.SQL("osm_id")
        if source_aware:
            source_fields = sql.SQL("""
                feature_id text NOT NULL,
                source_id text NOT NULL,
                source_url text,
                attribution text,
                license text,
            """)
            key_fields = sql.SQL("feature_id, source_id")
        cursor.execute(sql.SQL("""
            CREATE TABLE {table} (
                region text NOT NULL,
                geometry_type text NOT NULL,
                layer text NOT NULL,
                {source_fields}
                geom {geometry}(Geometry, {srid}) NOT NULL,
                properties jsonb NOT NULL,
                updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (region, geometry_type, layer, {key_fields})
            )
        """).format(table=table, source_fields=source_fields, geometry=sql.Identifier(postgis_schema, "geometry"),
                    srid=sql.Literal(WGS84_SRID), key_fields=key_fields))
        index = sql.SQL("CREATE INDEX ON {} USING gist (geom)") if source_aware else sql.SQL(
            "CREATE INDEX datageo_features_geom_gix ON {} USING gist (geom)",
        )
        cursor.execute(index.format(table))
    return postgis_schema
