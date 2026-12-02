"""统一提供通用地理要素和行政区划基础表的入库入口。"""

import psycopg2
from psycopg2 import sql

from ..core.database import database_transaction
from . import features
from .admin.tables import save_admin_to_database


__all__ = ["save_admin_to_database", "save_to_database", "save_source_to_database"]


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


class SourceWriter:
    """根据实际几何类型把同一来源的要素写入配置的表。"""

    # 保存当前来源的目标表和事务上下文。
    def __init__(self, cursor, schema, region, source):
        self.cursor = cursor
        self.schema = schema
        self.region = region
        self.source = source
        self.writers = {}

    # 同一几何目标表复用一个批量写入对象。
    def add(self, category, layer, feature):
        name = self.source["tables"][category]
        if name not in self.writers:
            table = sql.Identifier(self.schema, name)
            postgis_schema = features.prepare_table(self.cursor, self.schema, table, source_aware=True)
            self.writers[name] = features.PostGISWriter(self.cursor, table, postgis_schema, self.region, self.source)
        self.writers[name].add(category, layer, feature)


# 对每个来源单独提交事务。
def save_source_to_database(database, region, source, collect):
    schema = database["schema"]
    try:
        with database_transaction(database) as cursor:
            sink = SourceWriter(cursor, schema, region, source)
            report = collect(sink)
            for writer in sink.writers.values():
                writer.flush()
    except psycopg2.Error as exc:
        raise RuntimeError(f"{source['source_id']} 入库失败：{exc}") from exc

    counts = "，".join(f"{schema}.{name} {writer.count} 条" for name, writer in sink.writers.items())
    return f"{source['source_id']} 写入 {counts or '0 条要素'}，几何错误 {report['geometry_errors']} 条"
