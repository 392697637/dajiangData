"""天地图地名搜索、网格采集和 POI 输出。"""

from contextlib import closing
from datetime import datetime
import json
from math import isfinite
from pathlib import Path
import time

from ..config import DEFAULT_GRID_SIZE_M, DEFAULT_LAT, DEFAULT_LNG, DEFAULT_RADIUS_M
from .base import BaseCrawler
from .geo import bounds_to_map_bound, bounds_to_tianditu_polygon, generate_grid_rectangles
from .region_cache import reuse_district
from .regions import find_region


MAX_START = 300


class TiandituPOICrawler(BaseCrawler):
    """按行政区、中心点或矩形范围采集天地图 POI。"""

    # 加载搜索服务和分页配置。
    def __init__(self, config):
        super().__init__(config)
        self.api_url = config["api_url"]
        self.api_key = config.get("api_key", "")
        self.data_types = config.get("data_types", "")
        self.level = config.get("level", 12)
        self.page_size = config.get("page_size", 100)
        self.default_keyword = config.get("default_keyword", "学校")
        self.show = config.get("show", "2")
        self.request_delay = config.get("request_delay", 0.2)
        self.region_config = config.get("region_config", {})

    # 验证搜索服务 Key 和分页大小。
    def _check_api_key(self):
        if not self.api_key or self.api_key == "your_tianditu_api_key":
            raise ValueError("请先在 DATATIANDI/.env 中配置天地图搜索服务 Key")
        if not 1 <= self.page_size <= 300:
            raise ValueError("天地图分页大小须为 1 到 300")

    # 从当前库查找省、市或区县的边界。
    def _get_region_bounds_from_db(self, region_name):
        with closing(self._get_db_connection()) as connection:
            return find_region(connection, region_name)

    # 先匹配中国预设，再按全名、区划编码或简称从数据库查找。
    def _get_region(self, name):
        name = name.strip()
        if not name:
            raise ValueError("请输入行政区名称或编码")
        if name in ("东昌区", "聊城市东昌区"):
            name = "371502"
        for key, preset in self.region_config.items():
            if name in (key, preset.get("name"), preset.get("code")):
                return preset
        region = self._get_region_bounds_from_db(name)
        if region is None:
            raise ValueError(f"找不到行政区边界：{name}，请检查 jc_sheng、jc_shi 和 jc_xian")
        return region

    # 向天地图发送一个搜索请求。
    def _search(self, post_data):
        if self.request_delay > 0:
            time.sleep(self.request_delay)
        params = {
            "postStr": json.dumps(post_data, ensure_ascii=False, separators=(",", ":")),
            "type": "query",
            "tk": self.api_key,
        }
        return self._make_request(self.api_url, params=params).json()

    # 区分成功、无匹配结果和服务错误，避免把请求失败当成空页。
    def _extract_pois(self, data):
        if not isinstance(data, dict):
            raise ValueError("天地图接口返回了无效的响应")
        status = data.get("status") or {}
        code = data.get("code", status.get("infocode"))
        if str(code) == "301012":
            raise RuntimeError("天地图 Key 权限类型错误（301012），请配置搜索服务 V2.0 的服务端 Key")
        if str(code) not in ("0", "1000"):
            detail = status.get("cndesc") or data.get("msg") or data.get("message") or "未知错误"
            raise RuntimeError(f"天地图接口返回错误：{detail}（{code}）")

        pois = data.get("pois", [])
        if not isinstance(pois, list) or any(not isinstance(poi, dict) for poi in pois):
            raise ValueError("天地图接口返回了无效的 POI 列表")
        return pois

    # 按实际返回条数推进偏移，达到服务允许的偏移上限时提示截断。
    def _fetch_pois_paged(self, criteria):
        results = []
        start = 0
        while start <= MAX_START:
            data = self._search({**criteria, "start": str(start), "count": str(self.page_size)})
            pois = self._extract_pois(data)
            total = int(data["count"]) if data.get("count") is not None else None
            results.extend(pois)
            start += len(pois)
            if not pois or (total is not None and start >= total):
                break
            if len(pois) < self.page_size and total is None:
                break
        if start > MAX_START and (total is None or start < total):
            keyword = criteria["keyWord"]
            bounds = criteria.get("polygon") or criteria.get("mapBound") or criteria.get("pointLonlat")
            print(f"天地图搜索「{keyword}」在 {bounds} 达到分页偏移上限，结果可能截断")
        return results

    # 将一个或多个类别名称分别作为搜索词，并传入可选的服务分类编码。
    def _search_terms(self, query_type, keywords, **coordinates):
        terms = [keywords or self.default_keyword] if not isinstance(keywords, list) else keywords
        results = []
        for term in terms:
            criteria = {"keyWord": term, "queryType": str(query_type), **coordinates}
            if self.data_types:
                criteria["dataTypes"] = self.data_types
            if self.show:
                criteria["show"] = self.show
            results.extend(self._fetch_pois_paged(criteria))
        return results

    # 使用多边形接口查询连续网格，成功但无结果时查同范围的视野接口。
    def _fetch_grids(self, west, south, east, north, grid_size_m, keywords):
        total_grids, grids = generate_grid_rectangles(west, south, east, north, grid_size_m)
        print(f"开始查询 {total_grids} 个网格，网格边长 {grid_size_m:g} 米")
        pois = []
        for index, bounds in enumerate(grids, 1):
            tile = self._search_terms(10, keywords, polygon=bounds_to_tianditu_polygon(*bounds))
            if not tile:
                tile = self._search_terms(2, keywords, mapBound=bounds_to_map_bound(*bounds), level=str(self.level))
            print(f"[{index}/{total_grids}] 获取 {len(tile)} 条 POI")
            pois.extend(tile)
        return total_grids, pois

    # 使用天地图行政区编码过滤范围，缺少编码时匹配行政区名称。
    def _matches_region(self, poi, region):
        level = region.get("level")
        if level is None:
            return True
        field = {"province": "province", "city": "city", "district": "county"}[level]
        code = str(poi.get(field + "Code") or "")
        if len(code) == 9:
            code = code.removeprefix("156")
        if code and region["code"]:
            return code == region["code"]
        name = region["name"]
        return poi.get(field) in (name, name.removesuffix("省").removesuffix("市"))

    # 兼容原 Python 周边调用的千米半径，命令行通过 crawl_point 传入米。
    def crawl(self, lat=None, lng=None, radius=None, keywords=None, output_file=None):
        radius_m = DEFAULT_RADIUS_M if radius is None else radius * 1000
        return self.crawl_point(lat, lng, radius_m, keywords, output_file)

    # 按中心坐标和以米为单位的半径搜索。
    def crawl_point(self, lat=None, lng=None, radius_m=None, keywords=None, output_file=None):
        lat = DEFAULT_LAT if lat is None else lat
        lng = DEFAULT_LNG if lng is None else lng
        radius_m = DEFAULT_RADIUS_M if radius_m is None else radius_m
        if not (-90 <= lat <= 90 and -180 <= lng <= 180):
            raise ValueError("中心点经纬度超出有效范围")
        if not isfinite(radius_m) or radius_m <= 0 or int(radius_m) != radius_m:
            raise ValueError("天地图搜索半径须为大于 0 的整数米")
        self._check_api_key()
        pois = self._search_terms(
            3, keywords, pointLonlat=f"{lng},{lat}", queryRadius=str(int(radius_m)), level=str(self.level),
        )
        metadata = {"mode": "around", "location": {"lat": lat, "lng": lng}, "radius": radius_m, "keywords": keywords}
        return self._build_result(pois, output_file, metadata)

    # 按自定义矩形分网格，保留原有 Python 参数顺序。
    def crawl_bounds(self, lat_min, lat_max, lng_min, lng_max, keywords=None, output_file=None, grid_size_m=None):
        self._check_api_key()
        bounds = {"lat_min": lat_min, "lat_max": lat_max, "lng_min": lng_min, "lng_max": lng_max}
        grid_size_m = DEFAULT_GRID_SIZE_M if grid_size_m is None else grid_size_m
        total_grids, pois = self._fetch_grids(lng_min, lat_min, lng_max, lat_max, grid_size_m, keywords)
        metadata = {
            "mode": "bounds", "bounds": bounds, "keywords": keywords, "grid_size_m": grid_size_m,
            "total_grids": total_grids, "success_grids": total_grids, "fail_grids": 0,
        }
        return self._build_result(pois, output_file, metadata)

    # 按行政区边界采集并筛选所选区划的结果。
    def crawl_region(self, region_name, grid_size_m=None, keywords=None, output_file=None):
        region = self._get_region(region_name)
        if grid_size_m is None:
            grid_size_m = region.get("grid_size_km", DEFAULT_GRID_SIZE_M / 1000) * 1000
        terms = keywords or self.default_keyword
        if isinstance(terms, list):
            terms = sorted(set(terms))
            if len(terms) == 1:
                terms = terms[0]
        query = {
            "mode": "region", "region_code": region.get("code"), "keywords": terms,
            "grid_size_m": float(grid_size_m), "types": sorted(set(self.data_types.split(","))) if self.data_types else [],
        }

        # 完成所有网格后返回区划内的结果，接口报错时由调用方终止输出。
        def fetch():
            self._check_api_key()
            total_grids, pois = self._fetch_grids(
                region["lng_min"], region["lat_min"], region["lng_max"], region["lat_max"], grid_size_m, keywords,
            )
            metadata = {
                **query, "region": region["name"], "total_grids": total_grids,
                "success_grids": total_grids, "fail_grids": 0, "total_before_dedup": len(pois),
            }
            return [poi for poi in pois if self._matches_region(poi, region)], metadata

        table_name = None
        stored = False
        if region.get("level") == "district" and query["region_code"]:
            if self.project_id:
                table_name = self.db_table
            else:
                suffix = "" if terms == self.default_keyword else "_keywords"
                table_name = f"{self.db_table}_{query['region_code']}{suffix}" if self.db_table else None
            pois, metadata, stored = reuse_district(
                self, table_name, query, fetch, database_output=self.save_to_db and output_file is None,
            )
        else:
            pois, metadata = fetch()
        return self._build_result(pois, output_file, metadata, table_name=table_name, stored=stored)

    # 去重并按选定分类过滤，随后入库或导出点 GeoJSON。
    def _build_result(self, pois, output_file, metadata, *, table_name=None, stored=False):
        types = set(self.data_types.split(",")) if self.data_types else set()
        unique = []
        seen = set()
        for poi in pois:
            code = str(poi.get("typeCode") or poi.get("typecode") or "")
            if types and code not in types:
                continue
            poi_id = poi.get("hotPointID") or poi.get("id")
            if poi_id in seen:
                continue
            if poi_id:
                seen.add(poi_id)
            unique.append(poi)

        metadata = {**metadata, "types": sorted(types), "keywords": metadata["keywords"] or self.default_keyword}
        result = {"status": "success", "count": len(unique), "data": unique, "metadata": metadata}
        if self.save_to_db and output_file is None:
            target = table_name or self.db_table
            saved = len(unique)
            if not stored:
                table_options = {"table_name": table_name} if table_name else {}
                saved = self._save_pois_to_db(unique, "tianditu", metadata, **table_options)
                print(f"获取 {len(unique)} 条天地图 POI，入库 {saved} 条，表名 {target}")
            result.update(db_table=target, db_count=saved)
            return result

        features = []
        for poi in unique:
            lng, lat = self._parse_lng_lat(poi, "tianditu")
            geometry = None if lng is None else {"type": "Point", "coordinates": [lng, lat]}
            features.append({"type": "Feature", "geometry": geometry, "properties": poi})
        if not output_file:
            output_file = f"poi_{metadata['mode']}_{datetime.now():%Y%m%d_%H%M%S_%f}.geojson"
        path = Path(output_file)
        if path.suffix.lower() != ".geojson":
            path = path.with_name(path.name + ".geojson")
        result["output_file"] = self._save_json({"type": "FeatureCollection", "features": features, "metadata": metadata}, path)
        print(f"获取 {len(unique)} 条天地图 POI，GeoJSON 已保存到 {result['output_file']}")
        return result
