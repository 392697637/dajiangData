"""复用天地图区县的入库记录和本地采集结果。"""

from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3

from psycopg2 import OperationalError, sql
from psycopg2.extras import Json


# 查找同一区县、关键词、分类和网格大小的天地图入库记录。
def _load_saved_pois(cursor, table_name, query):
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

    filters = {key: value for key, value in query.items() if key != "keywords"}
    keywords = query["keywords"]
    terms = keywords if isinstance(keywords, list) else [keywords]
    terms = Json(terms)
    cursor.execute(sql.SQL("""
        SELECT raw_data, metadata
        FROM {}
        CROSS JOIN LATERAL (
            SELECT CASE jsonb_typeof(metadata -> 'keywords')
                WHEN 'array' THEN metadata -> 'keywords'
                ELSE jsonb_build_array(metadata -> 'keywords')
            END AS terms
        ) AS search
        WHERE source_platform = 'tianditu'
          AND metadata @> %s
          AND (metadata -> 'types') <@ %s
          AND search.terms @> %s AND search.terms <@ %s
          AND COALESCE(metadata ->> 'fail_grids', '0') = '0'
    """).format(table), (Json(filters), Json(query["types"]), terms, terms))
    rows = cursor.fetchall()
    if not rows:
        return None
    return [row[0] for row in rows], rows[0][1]


# 优先复用区县表和旧 POI 表，其次读本地缓存，全部未命中才请求接口。
def reuse_district(crawler, table_name, query, fetch, *, database_output):
    cache_dir = Path(crawler.output_dir) / ".poi-cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    identity = json.dumps(query, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    filename = sha256(identity.encode("utf-8")).hexdigest() + ".sqlite3"
    with closing(sqlite3.connect(cache_dir / filename, timeout=30)) as cache, cache:
        # 同条件的进程共用事务锁，避免重复请求天地图。
        cache.execute("BEGIN IMMEDIATE")
        cache.execute("CREATE TABLE IF NOT EXISTS result (id INTEGER PRIMARY KEY, payload TEXT NOT NULL)")
        try:
            with closing(crawler._get_db_connection()) as connection, connection.cursor() as cursor:
                for source in dict.fromkeys((table_name, crawler.db_table)):
                    if source is None:
                        continue
                    stored = _load_saved_pois(cursor, source, query)
                    if stored is not None:
                        pois, metadata = stored
                        print(f"复用数据库 {source} 的 {len(pois)} 条天地图 POI")
                        if source != table_name:
                            cache.execute(
                                "INSERT OR IGNORE INTO result VALUES (1, ?)",
                                (json.dumps([pois, metadata], ensure_ascii=False),),
                            )
                        return pois, metadata, source == table_name
        except OperationalError:
            if database_output:
                raise

        row = cache.execute("SELECT payload FROM result WHERE id = 1").fetchone()
        if row is not None:
            pois, metadata = json.loads(row[0])
            print(f"复用本地缓存中的 {len(pois)} 条天地图 POI")
            return pois, metadata, False

        pois, metadata = fetch()
        cache.execute("INSERT INTO result VALUES (1, ?)", (json.dumps([pois, metadata], ensure_ascii=False),))
        return pois, metadata, False
