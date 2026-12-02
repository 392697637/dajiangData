"""统一提供通用地理要素和行政区划基础表的入库入口。"""

import psycopg2
from psycopg2 import sql

from ..core.database import database_transaction
from . import features
from .admin.tables import save_admin_to_database


__all__ = ["save_admin_to_database", "save_to_database"]


# 一次区域处理使用一个事务，失败时回滚本次区域的数据库写入。
def save_to_database(database, region, collect):
    schema = database["schema"]
    table = sql.Identifier(schema, "features")
    try:
        with database_transaction(database) as cursor:
            postgis_schema = features.prepare_table(cursor, schema, table)
            writer = features.PostGISWriter(cursor, table, postgis_schema, region)
            report = collect(writer)
            writer.flush()
    except psycopg2.Error as exc:
        raise RuntimeError(f"PostGIS 入库失败：{exc}") from exc

    return (f"PostGIS {schema}.features，区域 {region}，写入或更新 {writer.count} 条要素，"
            f"几何错误 {report['geometry_errors']}，缺少面的行政关系 {report['relations_without_area']}")
