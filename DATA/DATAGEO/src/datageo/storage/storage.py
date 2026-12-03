"""统一创建及写入 DATAGEO 的 jc_ 图层表。"""

import psycopg2

from ..core.database import database_transaction, get_postgis_schema
from ..processing.layers import JC_TABLES
from . import features
from .admin import prepare_admin_tables, save_admin_to_database


__all__ = ["initialize_database", "save_admin_to_database", "save_source_to_database"]


def initialize_database(database, layers=None):
    """创建选定的图层表。未指定图层时也创建三张行政业务基础表。"""
    schema = database["schema"]
    selected = [layer for layer in JC_TABLES if not layers or layer in layers]
    try:
        with database_transaction(database) as cursor:
            postgis_schema = get_postgis_schema(cursor)
            features.prepare_schema(cursor, schema)
            for layer in selected:
                features.prepare_table(cursor, schema, postgis_schema, layer)
            if not layers:
                prepare_admin_tables(cursor, postgis_schema)
    except psycopg2.Error as exc:
        raise RuntimeError(f"建表失败：{exc}") from exc
    tables = [f"{schema}.{JC_TABLES[layer]}" for layer in selected]
    if not layers:
        tables.extend(("public.jc_sheng", "public.jc_shi", "public.jc_xian"))
    return "已准备表：" + "、".join(tables)


class SourceWriter:
    """将同一来源的不同图层写入各自的统一表。"""

    def __init__(self, cursor, schema, postgis_schema, region, source):
        self.cursor = cursor
        self.schema = schema
        self.postgis_schema = postgis_schema
        self.region = region
        self.source = source
        self.writers = {}

    def add(self, category, layer, feature):
        """复用图层写入器，行政区划级别使用统一行政表。"""
        family = self.source.get("layer") or feature["properties"].get("layer", "admin")
        if family not in self.writers:
            table = features.prepare_table(self.cursor, self.schema, self.postgis_schema, family)
            self.writers[family] = features.PostGISWriter(
                self.cursor, table, self.postgis_schema, self.region, family, self.source,
            )
        self.writers[family].add(category, layer, feature)


def save_source_to_database(database, region, source, collect):
    """按来源提交事务，失败时同时回滚该来源的数据及建表。"""
    schema = database["schema"]
    try:
        with database_transaction(database) as cursor:
            postgis_schema = get_postgis_schema(cursor)
            features.prepare_schema(cursor, schema)
            sink = SourceWriter(cursor, schema, postgis_schema, region, source)
            report = collect(sink)
            for writer in sink.writers.values():
                writer.flush()
    except psycopg2.Error as exc:
        raise RuntimeError(f"{source['source_id']} 入库失败：{exc}") from exc

    counts = "，".join(f"{schema}.{JC_TABLES[layer]} {writer.count} 条" for layer, writer in sink.writers.items())
    return f"{source['source_id']} 写入 {counts or '0 条要素'}，几何错误 {report['geometry_errors']} 条"
