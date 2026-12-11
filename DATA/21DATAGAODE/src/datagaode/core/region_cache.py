"""复用区县采集的入库记录和本地结果。"""

from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3

from psycopg2 import OperationalError, sql
from psycopg2.extras import Json


# 查找同一区县、关键词、分类和网格边长的高德入库记录。
def _load_saved_pois(crawler, table_name, query):
    with closing(crawler._get_db_connection()) as connection, connection.cursor() as cursor:
        table = sql.Identifier(table_name)
        cursor.execute(
            """
            SELECT count(*) FROM pg_attribute
            WHERE attrelid = to_regclass(%s) AND attnum > 0 AND NOT attisdropped
              AND attname IN ('metadata', 'raw_data', 'source_platform')
            """,
            (table.as_string(cursor),),
        )
        if cursor.fetchone()[0] != 3:
            return None
        cursor.execute(sql.SQL("""
            SELECT raw_data, metadata
            FROM {}
            WHERE source_platform = 'amap'
              AND metadata @> %s
              AND (metadata -> 'types') <@ %s
              AND COALESCE(metadata ->> 'fail_grids', '0') = '0'
        """).format(table), (Json(query), Json(query["types"])))
        rows = cursor.fetchall()
    if not rows:
        return None
    return [row[0] for row in rows], rows[0][1]


# 优先读入库记录，其次读本地缓存，未命中时才运行一次完整采集。
def reuse_district(crawler, table_name, query, fetch, *, database_output):
    cache_dir = Path(crawler.output_dir) / ".poi-cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    identity = json.dumps(query, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    filename = sha256(identity.encode("utf-8")).hexdigest() + ".sqlite3"
    with closing(sqlite3.connect(cache_dir / filename, timeout=30)) as cache, cache:
        # 同条件的进程共用事务锁，避免同时发起重复采集。
        cache.execute("BEGIN IMMEDIATE")
        cache.execute("CREATE TABLE IF NOT EXISTS result (id INTEGER PRIMARY KEY, payload TEXT NOT NULL)")
        try:
            stored = _load_saved_pois(crawler, table_name, query)
        except OperationalError:
            if database_output:
                raise
            stored = None
        if stored is not None:
            pois, metadata = stored
            print(f"复用数据库 {table_name} 的 {len(pois)} 条 POI")
            return pois, metadata, True

        row = cache.execute("SELECT payload FROM result WHERE id = 1").fetchone()
        if row is not None:
            pois, metadata = json.loads(row[0])
            print(f"复用本地缓存中的 {len(pois)} 条 POI")
            return pois, metadata, False

        pois, metadata = fetch()
        cache.execute("INSERT INTO result VALUES (1, ?)", (json.dumps([pois, metadata], ensure_ascii=False),))
        return pois, metadata, False
