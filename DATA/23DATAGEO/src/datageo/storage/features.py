"""定义统一的 jc_ 图层表和批量写入规则。"""

from psycopg2 import sql
from psycopg2.extras import Json, execute_values

from ..core.coordinates import WGS84_SRID, postgis_geometry
from ..core.database import BATCH_SIZE, lock_storage
from ..processing.attributes import NUMBER_FIELDS, TEXT_FIELDS, normalized_fields
from ..processing.layers import JC_TABLES, LAYER_GEOMETRIES


_KEYS = ("provider", "source_id", "region", "geometry_type", "layer", "feature_id")
_METADATA = ("source_url", "attribution", "license")


def prepare_schema(cursor, schema, *, create=True):
    """创建配置所指定的成果 schema，并串行处理同一 schema 的建表。"""
    lock_storage(cursor, f"datageo:jc:{schema}")
    if not create:
        return
    cursor.execute("SELECT pg_catalog.to_regnamespace(%s)", (sql.Identifier(schema).as_string(cursor),))
    if cursor.fetchone()[0] is None:
        cursor.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))


def prepare_table(cursor, schema, postgis_schema, layer):
    """创建图层表和空间索引，已有表补齐新业务字段。"""
    table = sql.Identifier(schema, JC_TABLES[layer])
    field_types = {name: "text" for name in TEXT_FIELDS[layer]}
    field_types.update({name: "double precision" for name in NUMBER_FIELDS.get(layer, {})})
    cursor.execute("SELECT pg_catalog.to_regclass(%s)::oid", (table.as_string(cursor),))
    oid = cursor.fetchone()[0]
    if oid is not None:
        cursor.execute("""
            SELECT attname FROM pg_catalog.pg_attribute
            WHERE attrelid = %s AND attnum > 0 AND NOT attisdropped
        """, (oid,))
        existing = {row[0] for row in cursor.fetchall()}
        changes = [sql.SQL("ADD COLUMN IF NOT EXISTS {} {}").format(sql.Identifier(name), sql.SQL(field_type))
                   for name, field_type in field_types.items() if name not in existing]
        if changes:
            cursor.execute(sql.SQL("ALTER TABLE {} {}").format(table, sql.SQL(", ").join(changes)))
        return table
    fields = [
        sql.SQL("{} {}").format(sql.Identifier(name), sql.SQL(field_type))
        for name, field_type in field_types.items()
    ]
    cursor.execute(sql.SQL("""
        CREATE TABLE {table} (
            provider text NOT NULL,
            source_id text NOT NULL,
            region text NOT NULL,
            geometry_type text NOT NULL CHECK (geometry_type IN ({categories})),
            layer text NOT NULL,
            feature_id text NOT NULL,
            name text,
            source_url text,
            attribution text,
            license text,
            geom {geometry}(Geometry, {srid}) NOT NULL,
            properties jsonb NOT NULL,
            updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY ({keys})
            {fields}
        )
    """).format(
        table=table,
        categories=sql.SQL(", ").join(map(sql.Literal, LAYER_GEOMETRIES[layer])),
        geometry=sql.Identifier(postgis_schema, "geometry"), srid=sql.Literal(WGS84_SRID),
        keys=sql.SQL(", ").join(map(sql.Identifier, _KEYS)),
        fields=sql.SQL(", ") + sql.SQL(", ").join(fields) if fields else sql.SQL(""),
    ))
    cursor.execute(sql.SQL("CREATE INDEX ON {} USING gist (geom)").format(table))
    return table


class PostGISWriter:
    """按来源、地区、几何类别和要素编号写入一个图层表。"""

    def __init__(self, cursor, table, postgis_schema, region, layer, source):
        self.cursor = cursor
        self.region = region
        self.layer = layer
        self.source = source
        self.pending = {}
        self.count = 0
        self.field_names = ("name", *TEXT_FIELDS[layer], *NUMBER_FIELDS.get(layer, {}))
        values = (*_KEYS, *_METADATA, *self.field_names, "properties", "geom")
        updates = values[len(_KEYS):]
        self.upsert = sql.SQL("""
            INSERT INTO {table} ({columns}) VALUES %s
            ON CONFLICT ({keys}) DO UPDATE SET {updates}, updated_at = CURRENT_TIMESTAMP
        """).format(
            table=table, columns=sql.SQL(", ").join(map(sql.Identifier, values)),
            keys=sql.SQL(", ").join(map(sql.Identifier, _KEYS)),
            updates=sql.SQL(", ").join(
                sql.SQL("{} = {}").format(sql.Identifier(name), sql.Identifier("excluded", name))
                for name in updates
            ),
        )
        self.template = sql.SQL("({}, {})").format(
            sql.SQL(", ").join([sql.Placeholder()] * (len(values) - 1)), postgis_geometry(postgis_schema),
        ).as_string(cursor)

    def add(self, category, layer, feature):
        """缓存一个要素，按目标主键覆盖同一批次的重复输入。"""
        if category not in LAYER_GEOMETRIES[self.layer]:
            raise ValueError(f"{self.layer} 图层不支持 {category} 几何类型")
        properties = feature["properties"]
        fields = normalized_fields(self.layer, properties)
        key = (category, layer, feature["id"])
        self.pending[key] = (
            self.source["provider"], self.source["source_id"], self.region, *key,
            *(self.source.get(key) for key in _METADATA),
            *(fields[name] for name in self.field_names), Json(properties), Json(feature["geometry"]),
        )
        if len(self.pending) >= BATCH_SIZE:
            self.flush()

    def flush(self):
        """批量插入或更新本事务的要素。"""
        if self.pending:
            execute_values(self.cursor, self.upsert, list(self.pending.values()),
                           template=self.template, page_size=BATCH_SIZE)
            self.count += len(self.pending)
            self.pending.clear()
