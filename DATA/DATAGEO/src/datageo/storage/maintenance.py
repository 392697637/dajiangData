"""备份 DATAGEO 图层表，按命令保留、清空或重建原表。"""

from datetime import datetime, timedelta, timezone

import psycopg2
from psycopg2 import sql

from ..core.database import database_transaction, get_postgis_schema
from ..processing.layers import JC_TABLES
from .features import prepare_schema, prepare_table


def maintain_tables(database, layers, action):
    """在一个事务中备份选定的图层，并按需清空或重建。"""
    schema = database["schema"]
    label = {"backup": "备份", "clear": "清空", "reset": "重建"}[action]
    rebuild = action == "reset"
    lock_mode = sql.SQL("ACCESS SHARE" if action == "backup" else "ACCESS EXCLUSIVE")
    results = []
    tables_to_clear = []
    try:
        with database_transaction(database) as cursor:
            postgis_schema = get_postgis_schema(cursor) if rebuild else None
            prepare_schema(cursor, schema, create=rebuild)
            cursor.execute("SET LOCAL row_security = off")
            stamp = datetime.now(timezone(timedelta(hours=8))).strftime("%Y%m%d_%H%M%S_%f")
            for layer, name in JC_TABLES.items():
                if layers and layer not in layers:
                    continue
                table = sql.Identifier(schema, name)
                cursor.execute("SELECT pg_catalog.to_regclass(%s)", (table.as_string(cursor),))
                if cursor.fetchone()[0] is None:
                    if rebuild:
                        prepare_table(cursor, schema, postgis_schema, layer)
                    results.append(f"{schema}.{name} " + ("已新建" if rebuild else "尚未建表"))
                    continue

                backup_name = f"{name}_bak_{stamp}"
                cursor.execute(sql.SQL("LOCK TABLE ONLY {} IN {} MODE").format(table, lock_mode))
                count = _copy_to_backup(cursor, table, sql.Identifier(schema, backup_name))
                if rebuild:
                    cursor.execute(sql.SQL("DROP TABLE {} RESTRICT").format(table))
                    prepare_table(cursor, schema, postgis_schema, layer)
                elif action == "clear":
                    tables_to_clear.append(sql.SQL("ONLY {}").format(table))
                status = "" if action == "backup" else f"已{label}，"
                results.append(f"{schema}.{name} {status}备份到 {schema}.{backup_name}（{count} 条）")

            if tables_to_clear:
                cursor.execute(sql.SQL("TRUNCATE TABLE {} RESTRICT").format(sql.SQL(", ").join(tables_to_clear)))
    except psycopg2.Error as exc:
        raise RuntimeError(f"{label}失败，已回滚：{exc}") from exc
    return "\n".join(results)


def _copy_to_backup(cursor, table, backup):
    """复制已锁定原表的列、索引和记录，并返回行数。"""
    cursor.execute(sql.SQL("CREATE TABLE {} (LIKE {} INCLUDING ALL)").format(backup, table))
    cursor.execute(sql.SQL("INSERT INTO {} SELECT * FROM ONLY {}").format(backup, table))
    return cursor.rowcount
