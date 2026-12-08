"""高德 POI 的周边查询、分网格采集和结果输出。"""

from contextlib import closing
from datetime import datetime
from math import isfinite
from pathlib import Path
import time

from ..config import (
    DEFAULT_DISTRICT_GRID_SIZE_KM, DEFAULT_GRID_SIZE_M, DEFAULT_LAT, DEFAULT_LNG, DEFAULT_RADIUS_M,
    DEFAULT_REQUEST_DELAY_SECONDS, MAX_RADIUS_M,
)
from .base import BaseCrawler
from .geo import bounds_to_amap_polygon, generate_grid_rectangles
from .region_cache import reuse_district
from .regions import find_region


PAGE_RESULTS_LIMIT = 200


class AmapPOICrawler(BaseCrawler):
    """使用高德的周边及多边形搜索接口采集 POI。"""

    # 加载接口地址、分类、分页和搜索范围的默认配置。
    def __init__(self, config):
        super().__init__(config)
        self.around_api_url = config.get("around_api_url") or config.get("api_url")
        self.polygon_api_url = config.get("polygon_api_url", "https://restapi.amap.com/v5/place/polygon")
        self.api_key = config.get("api_key", "")
        self.poi_types = config.get("poi_types", [])
        self.radius = config.get("radius", DEFAULT_RADIUS_M)
        self.page_size = config.get("page_size", 20)
        self.polygon_page_size = config.get("polygon_page_size", 25)
        self.extensions = config.get("extensions", "all")
        self.request_delay = config.get("request_delay", DEFAULT_REQUEST_DELAY_SECONDS)
        self.region_config = config.get("region_config", {})

    # 验证已配置 Web 服务 Key。
    def _check_api_key(self):
        if not self.api_key or self.api_key == "your_amap_api_key":
            raise ValueError("请先在 DATAGAODE/.env 中配置高德 Web 服务 Key")

    # 查询省市县边界，并在查询完成后关闭连接。
    def _get_region_bounds_from_db(self, region_name):
        with closing(self._get_db_connection()) as connection:
            return find_region(connection, region_name)

    # 解析预设名称或编码，其他区域使用数据库边界。
    def _get_region(self, name):
        name = name.strip()
        if not name:
            raise ValueError("请输入行政区名称或编码")
        if name in ("东昌区", "聊城市东昌区"):
            name = "371502"
        for key, preset in self.region_config.items():
            if name in (key, preset.get("name"), preset.get("code")):
                return {**preset, "name_en": key}
        region = self._get_region_bounds_from_db(name)
        if region is None:
            raise ValueError(f"找不到行政区边界：{name}，请检查 jc_sheng、jc_shi 和 jc_xian")
        return region

    # 对限流错误退避重试，其他接口错误直接中止当前批次。
    def _request_poi_page(self, url, params):
        for attempt in range(5):
            if self.request_delay > 0:
                time.sleep(self.request_delay)
            response = self._make_request(url, params=params).json()
            if str(response.get("status")) == "1":
                pois = response.get("pois", [])
                if not isinstance(pois, list) or any(not isinstance(poi, dict) for poi in pois):
                    raise ValueError("高德接口返回了无效的 POI 列表")
                return response, pois
            info = response.get("info", "未知错误")
            code = response.get("infocode", "")
            if str(code) == "10009":
                raise RuntimeError("高德 Key 平台类型不匹配（10009），请将 GAODE_API_KEY 设置为 Web 服务 Key")
            if (info != "CUQPS_HAS_EXCEEDED_THE_LIMIT" and str(code) != "10021") or attempt == 4:
                raise RuntimeError(f"高德接口返回错误：{info}（{code}）")
            seconds = 2 ** attempt * 10
            print(f"高德接口限流，{seconds} 秒后重试")
            time.sleep(seconds)

    # 依次查询所选分类的周边结果，按 v3 响应的总数翻页。
    def _fetch_pois_around(self, lat, lng, keywords=None, radius=None):
        params = {
            "key": self.api_key, "location": f"{lng:.6f},{lat:.6f}",
            "radius": self.radius if radius is None else radius,
            "offset": self.page_size, "extensions": self.extensions, "output": "json",
        }
        if keywords:
            params["keywords"] = keywords
        results = []
        for poi_type in self.poi_types or [None]:
            query = dict(params)
            if poi_type is not None:
                query["types"] = poi_type
            page = 1
            fetched = 0
            while fetched < PAGE_RESULTS_LIMIT:
                response, pois = self._request_poi_page(self.around_api_url, {**query, "page": page})
                results.extend(pois[:PAGE_RESULTS_LIMIT - fetched])
                fetched += len(pois)
                total = response.get("count")
                if len(pois) < self.page_size or (total is not None and page * self.page_size >= int(total)):
                    break
                page += 1
            if fetched >= PAGE_RESULTS_LIMIT:
                print(f"周边搜索分类 {poi_type or '默认'} 达到高德 {PAGE_RESULTS_LIMIT} 条分页上限，结果可能截断")
        return results

    # 按 v5 每页实际返回数量翻页，并提示触及单组参数的 200 条上限。
    def _fetch_pois_polygon(self, polygon, keywords=None):
        params = {
            "key": self.api_key, "polygon": polygon, "page_size": self.polygon_page_size,
            "output": "json",
        }
        if keywords:
            params["keywords"] = keywords
        if self.poi_types:
            params["types"] = "|".join(self.poi_types)
        results = []
        page = 1
        while len(results) < PAGE_RESULTS_LIMIT:
            _, pois = self._request_poi_page(self.polygon_api_url, {**params, "page_num": page})
            results.extend(pois)
            if len(pois) < self.polygon_page_size:
                break
            page += 1
        if len(results) >= PAGE_RESULTS_LIMIT:
            print(f"网格 {polygon} 达到高德 {PAGE_RESULTS_LIMIT} 条分页上限，结果可能截断")
        return results[:PAGE_RESULTS_LIMIT]

    # 按高德 POI ID 去重，保留首次出现的记录。
    def _dedupe_pois(self, pois):
        seen = set()
        unique = []
        for poi in pois:
            poi_id = poi.get("id")
            if poi_id in seen:
                continue
            if poi_id:
                seen.add(poi_id)
            unique.append(poi)
        return unique

    # 查询连续矩形网格，任一请求失败时由调用方终止输出。
    def _fetch_grids(self, west, south, east, north, grid_size_m, keywords):
        total_grids, grids = generate_grid_rectangles(west, south, east, north, grid_size_m)
        print(f"开始查询 {total_grids} 个网格，网格边长 {grid_size_m:g} 米")
        pois = []
        for index, polygon in enumerate(grids, 1):
            tile = self._fetch_pois_polygon(polygon, keywords=keywords)
            print(f"[{index}/{total_grids}] 获取 {len(tile)} 条 POI")
            pois.extend(tile)
        return total_grids, pois

    # 优先使用区划编码过滤，接口缺少编码时使用行政区名称。
    def _matches_region(self, poi, region):
        level = region.get("level")
        name = region["name"]
        code = region.get("code")
        adcode = poi.get("adcode")
        if level == "province":
            pcode = poi.get("pcode")
            if code and pcode:
                return str(pcode) == code
            if code and adcode and len(str(adcode)) == 6:
                return str(adcode)[:2] == code[:2]
            return poi.get("pname") == name or poi.get("pname") == name.removesuffix("省")
        if level == "city":
            if code and adcode and len(str(adcode)) == 6:
                return str(adcode)[:4] == code[:4]
            return poi.get("cityname") == name or poi.get("cityname") == name.removesuffix("市")
        if level == "district":
            return str(adcode) == code if adcode and code else poi.get("adname") == name
        return True

    # 按中心点和半径调用高德周边搜索，使用同一套输出规则。
    def crawl(self, lat=None, lng=None, radius=None, keywords=None, output_file=None):
        lat = DEFAULT_LAT if lat is None else lat
        lng = DEFAULT_LNG if lng is None else lng
        radius = self.radius if radius is None else radius
        if not (-90 <= lat <= 90 and -180 <= lng <= 180):
            raise ValueError("中心点经纬度超出有效范围")
        if not isfinite(radius) or not 0 < radius <= MAX_RADIUS_M or int(radius) != radius:
            raise ValueError(f"高德搜索半径须为 1 到 {MAX_RADIUS_M} 米之间的整数")
        self._check_api_key()
        pois = self._dedupe_pois(self._fetch_pois_around(lat, lng, keywords=keywords, radius=int(radius)))
        metadata = {"mode": "around", "location": {"lat": lat, "lng": lng}, "radius": radius, "keywords": keywords}
        return self._build_result(pois, output_file, metadata)

    # 按自定义矩形分网格搜索，保留旧的四边界参数顺序。
    def crawl_bounds(self, lat_min, lat_max, lng_min, lng_max, keywords=None, output_file=None, grid_size_m=None):
        self._check_api_key()
        bounds = {"lat_min": lat_min, "lat_max": lat_max, "lng_min": lng_min, "lng_max": lng_max}
        grid_size_m = DEFAULT_GRID_SIZE_M if grid_size_m is None else grid_size_m
        total_grids, pois = self._fetch_grids(lng_min, lat_min, lng_max, lat_max, grid_size_m, keywords)
        metadata = {
            "mode": "bounds", "bounds": bounds, "keywords": keywords, "grid_size_m": grid_size_m,
            "total_grids": total_grids, "success_grids": total_grids, "fail_grids": 0,
        }
        return self._build_result(self._dedupe_pois(pois), output_file, metadata)

    # 按行政区边界采集，保留现有按区划编码和关键词的分表规则。
    def crawl_region(self, region_name, grid_size_m=None, keywords=None, output_file=None):
        region = self._get_region(region_name)
        if grid_size_m is None:
            default_km = DEFAULT_DISTRICT_GRID_SIZE_KM if region.get("level") == "district" else DEFAULT_GRID_SIZE_M / 1000
            grid_size_m = region.get("grid_size_km", default_km) * 1000
        suffix = "_keywords" if keywords else ""
        table_name = f"gis_poi_gd_{region['name_en']}{suffix}"
        query = {
            "mode": "region", "region_code": region.get("code"), "keywords": keywords,
            "grid_size_m": float(grid_size_m), "types": sorted(set(self.poi_types)),
        }

        # 查询网格并保留本区县的记录，全部成功后才返回采集结果。
        def fetch():
            self._check_api_key()
            total_grids, pois = self._fetch_grids(
                region["lng_min"], region["lat_min"], region["lng_max"], region["lat_max"], grid_size_m, keywords,
            )
            metadata = {
                **query, "region": region["name"], "grid_size_km": grid_size_m / 1000,
                "total_grids": total_grids, "success_grids": total_grids, "fail_grids": 0,
                "total_before_dedup": len(pois),
            }
            matched = [poi for poi in self._dedupe_pois(pois) if self._matches_region(poi, region)]
            return matched, metadata

        stored = False
        if region.get("level") == "district" and query["region_code"]:
            pois, metadata, stored = reuse_district(
                self, table_name, query, fetch, database_output=self.save_to_db and output_file is None,
            )
        else:
            pois, metadata = fetch()
        return self._build_result(pois, output_file, metadata, table_name, stored=stored)

    # 按选择保存数据库或点 GeoJSON，并返回本次采集结果。
    def _build_result(self, pois, output_file, metadata, table_name=None, *, stored=False):
        metadata = {**metadata, "types": self.poi_types, "coordinate_system": "GCJ-02"}
        result = {"status": "success", "count": len(pois), "data": pois, "metadata": metadata}
        if self.save_to_db and output_file is None:
            target = table_name or self.db_table
            comment = f"高德 POI 表（{metadata['region']}）" if table_name and not metadata["keywords"] else None
            saved = len(pois)
            if not stored:
                saved = self._save_pois_to_db(pois, "amap", metadata, table_name=target, table_comment=comment)
                print(f"获取 {len(pois)} 条高德 POI，入库 {saved} 条，表名 {target}")
            result.update(db_table=target, db_count=saved, tables=[{"table": target, "count": saved}])
            return result

        features = []
        for poi in pois:
            lng, lat = self._parse_lng_lat(poi, "amap")
            geometry = None if lng is None else {"type": "Point", "coordinates": [lng, lat]}
            features.append({"type": "Feature", "geometry": geometry, "properties": poi})
        if not output_file:
            output_file = f"poi_{metadata['mode']}_{datetime.now():%Y%m%d_%H%M%S_%f}.geojson"
        path = Path(output_file)
        if path.suffix.lower() != ".geojson":
            path = path.with_name(path.name + ".geojson")
        saved_path = self._save_json({"type": "FeatureCollection", "features": features, "metadata": metadata}, path)
        print(f"获取 {len(pois)} 条高德 POI，GeoJSON 已保存到 {saved_path}")
        result["output_file"] = saved_path
        return result
