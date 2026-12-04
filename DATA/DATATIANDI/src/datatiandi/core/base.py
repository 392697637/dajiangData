"""为天地图采集提供 HTTP、文件输出和 PostGIS 存储。"""

from contextlib import closing
import json
from math import isfinite
from pathlib import Path
import re
from tempfile import NamedTemporaryFile

from psycopg2 import connect, sql
from psycopg2.extras import Json, execute_values
import requests


class BaseCrawler:
    # 加载网络、文件目录和数据库配置。
    def __init__(self, config):
        self.config = config
        self.timeout = config.get("timeout", 30)
        self.output_dir = config.get("output_dir", "output")
        self.save_to_db = config.get("save_to_db", False)
        self.project_id = config.get("project_id")
        if self.project_id is not None:
            self.project_id = str(self.project_id).strip()
            if not self.project_id:
                raise ValueError("项目 ID 不能为空")
            if not re.fullmatch(r"[A-Za-z0-9_]+", self.project_id):
                raise ValueError("项目 ID 只能包含字母、数字、下划线")
            self.db_table = f"gis_poi_td_{self.project_id}"
        else:
            self.db_table = config.get("db_table")
        self.db_config = config.get("db_config", {})

    # 发送 HTTP 请求，错误消息避免包含带 Key 的完整请求地址。
    def _make_request(self, url, method="GET", params=None, headers=None, data=None):
        try:
            response = requests.request(method, url, params=params, headers=headers, data=data, timeout=self.timeout)
            response.raise_for_status()
            return response
        except requests.HTTPError as error:
            response = error.response
            try:
                status = response.json().get("status") or {}
                code = status.get("infocode")
                detail = status.get("cndesc")
            except (ValueError, AttributeError):
                code = detail = None
            if str(code) == "301012":
                raise RuntimeError("天地图 Key 权限类型错误（301012），请配置搜索服务 V2.0 的服务端 Key") from None
            if detail and code:
                raise RuntimeError(f"天地图接口返回错误：{detail}（{code}）") from None
            raise RuntimeError(f"天地图 HTTP 请求失败，状态码 {response.status_code}") from None
        except requests.RequestException as error:
            raise RuntimeError(f"天地图 HTTP 请求失败（{type(error).__name__}）") from None

    # 将 JSON 写入临时文件后替换目标文件，支持相对目录和绝对路径。
    def _save_json(self, data, filename):
        path = (Path(self.output_dir) / filename).absolute()
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = None
        try:
            with NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as file:
                temporary = Path(file.name)
                json.dump(data, file, ensure_ascii=False, allow_nan=False)
                file.write("\n")
            temporary.replace(path)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
        return str(path)

    # 按项目配置连接 PostgreSQL。
    def _get_db_connection(self):
        return connect(
            host=self.db_config.get("host"),
            port=self.db_config.get("port"),
            dbname=self.db_config.get("database"),
            user=self.db_config.get("user"),
            password=self.db_config.get("password"),
        )

    # 使用轻量查询检查数据库连接。
    def ensure_db_connection(self):
        with closing(self._get_db_connection()) as connection, connection.cursor() as cursor:
            cursor.execute("SELECT 1")

    # 解析天地图 POI 点坐标，无法使用的坐标以空值保存。
    def _parse_lng_lat(self, poi, platform):
        position = poi.get("lonlat")
        if isinstance(position, str) and "," in position:
            longitude, latitude = position.split(",", 1)
        else:
            longitude = next((poi[key] for key in ("lon", "lng", "longitude") if poi.get(key) not in (None, "")), None)
            latitude = next((poi[key] for key in ("lat", "latitude") if poi.get(key) not in (None, "")), None)
        try:
            lng, lat = float(longitude), float(latitude)
        except (TypeError, ValueError):
            return None, None
        if isfinite(lng) and isfinite(lat) and -180 <= lng <= 180 and -90 <= lat <= 90:
            return lng, lat
        return None, None

    # 将天地图 POI 映射到现有列，并保留接口原始字段。
    def _normalize_poi_row(self, poi, platform, metadata):
        lng, lat = self._parse_lng_lat(poi, platform)
        return (
            platform, poi.get("hotPointID") or poi.get("id"), poi.get("name"),
            poi.get("typeCode") or poi.get("typecode"), poi.get("typeName") or poi.get("type"),
            poi.get("address") or poi.get("addr"), poi.get("province"), poi.get("city"),
            poi.get("county") or poi.get("district"), lng, lat, Json(poi), Json(metadata or {}),
        )

    # 在当前事务中重建指定的 POI 表并创建索引。
    def _ensure_poi_table(self, cursor, table_name, table_comment):
        table = sql.Identifier(table_name)
        cursor.execute(sql.SQL("DROP TABLE IF EXISTS {}").format(table))
        cursor.execute(sql.SQL("""
            CREATE TABLE {} (
                id BIGSERIAL PRIMARY KEY,
                source_platform VARCHAR(32) NOT NULL,
                poi_id VARCHAR(128),
                name TEXT,
                type_code TEXT,
                type_name TEXT,
                address TEXT,
                province TEXT,
                city TEXT,
                district TEXT,
                lng DOUBLE PRECISION,
                lat DOUBLE PRECISION,
                geom geometry(Point, 4326),
                raw_data JSONB NOT NULL,
                metadata JSONB,
                created_at TIMESTAMPTZ DEFAULT now(),
                updated_at TIMESTAMPTZ DEFAULT now(),
                UNIQUE (source_platform, poi_id)
            )
        """).format(table))
        for column, method in (("geom", "GIST"), ("type_code", "BTREE"), ("name", "BTREE")):
            cursor.execute(
                sql.SQL("CREATE INDEX {} ON {} USING {} ({})").format(
                    sql.Identifier(f"idx_{table_name}_{column}"), table, sql.SQL(method), sql.Identifier(column),
                )
            )
        if table_comment:
            cursor.execute(sql.SQL("COMMENT ON TABLE {} IS %s").format(table), (table_comment,))
            comments = {
                "id": "主键 ID", "source_platform": "数据源平台", "poi_id": "POI 唯一标识",
                "name": "POI 名称", "type_code": "POI 分类编码", "type_name": "POI 类型名称",
                "address": "详细地址", "province": "省份", "city": "城市", "district": "区县",
                "lng": "天地图经度", "lat": "天地图纬度", "geom": "空间点位，使用天地图源坐标",
                "raw_data": "原始 JSON 数据", "metadata": "采集元数据",
                "created_at": "创建时间", "updated_at": "更新时间",
            }
            for column, comment in comments.items():
                cursor.execute(
                    sql.SQL("COMMENT ON COLUMN {}.{} IS %s").format(table, sql.Identifier(column)),
                    (comment,),
                )

    # 在一个事务中重建并写入目标表，失败时回滚整批写入。
    def _save_pois_to_db(self, pois, platform, metadata=None, table_name=None, table_comment=None):
        if not self.save_to_db or not pois:
            return 0
        table_name = table_name or self.db_table
        if not table_name:
            raise ValueError("未配置 POI 入库表名 db_table")
        rows = []
        for poi in pois:
            row = self._normalize_poi_row(poi, platform, metadata)
            rows.append((*row, row[9], row[10]))

        statement = sql.SQL("""
            INSERT INTO {} (
                source_platform, poi_id, name, type_code, type_name, address,
                province, city, district, lng, lat, raw_data, metadata, geom
            ) VALUES %s
            ON CONFLICT (source_platform, poi_id) DO NOTHING
        """).format(sql.Identifier(table_name))
        template = (
            "(%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, "
            "ST_SetSRID(ST_MakePoint(%s::double precision, %s::double precision), 4326))"
        )
        with closing(self._get_db_connection()) as connection, connection, connection.cursor() as cursor:
            cursor.execute(
                "SELECT pg_advisory_xact_lock(hashtext(current_schema()::text), hashtext(%s))", (table_name,)
            )
            self._ensure_poi_table(cursor, table_name, table_comment)
            execute_values(cursor, statement, rows, template=template, page_size=500)
            cursor.execute(sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier(table_name)))
            return cursor.fetchone()[0]

    # 由具体采集器实现数据查询入口。
    def crawl(self, **kwargs):
        raise NotImplementedError("子类必须实现 crawl 方法")
