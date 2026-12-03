"""调用大疆接口执行单点查询和网格采集，汇总区域结果后按配置入库。"""

from contextlib import closing
from datetime import datetime
from functools import partial
from math import isfinite
from pathlib import Path

from ..config import DEFAULT_GRID_SIZE_KM, DEFAULT_LAT, DEFAULT_LNG, DEFAULT_RADIUS, DEFAULT_REGION
from .base import BaseCrawler
from .geo import generate_grid_points, generate_grid_rectangles, latlng_to_rectangle, parse_dji_response
from .storage import find_region, replace_flyzones


# 将要素封装成单点和批量模式共用的 EPSG:4326 GeoJSON 要素集合。
def _feature_collection(features):
    return {
        "type": "FeatureCollection",
        "features": features,
        "crs": {
            "type": "name",
            "properties": {"name": "urn:ogc:def:crs:EPSG::4326"},
        },
    }


class DJIFlySafeCrawler(BaseCrawler):
    """按机型查询大疆飞行限制区，支持单点、行政区和自定义范围。"""

    # 初始化接口地址、默认机型、筛选级别和区域预设。
    def __init__(self, config):
        super().__init__(config)
        self.api_url = config["api_url"]
        self.drones_api_url = config["drones_api_url"]
        self.params = config.get("params", {})
        self.drone_model = self.params.get("default_drone", "dji-mavic-3")
        self.zones_mode = self.params.get("zones_mode", "flysafe_website")
        self.levels = self.params.get("levels", "0,1,2,3,7,8,10")
        self.drones_list = None
        self.region_config = config.get("region_config", {})

    # 获取并缓存支持的机型列表，可用 force_refresh 强制重新请求。
    def get_drones_list(self, force_refresh=False):
        if self.drones_list and not force_refresh:
            return self.drones_list
        try:
            response = self._make_request(self.drones_api_url)
            response.encoding = "utf-8"
            drones = response.json().get("drones")
            if isinstance(drones, list):
                self.drones_list = drones
                print(f"已获取 {len(drones)} 个无人机型号")
                return drones
        except (RuntimeError, ValueError, AttributeError) as exc:
            print(f"获取无人机型号列表失败：{exc}")
        return []

    # 在终端列出支持的机型及命令行使用的型号标识。
    def list_drones(self):
        drones = self.get_drones_list()
        if not drones:
            print("无法获取无人机型号列表")
            return
        for index, drone in enumerate(drones, 1):
            print(f"{index:2d}. {drone['name']} ({drone['slug']})")

    # 检查并更新当前机型，机型未列出时提示后继续使用传入值。
    def set_drone_model(self, drone_slug):
        drones = self.get_drones_list()
        if drones and not any(drone.get("slug") == drone_slug for drone in drones):
            print(f"警告：无人机型号 {drone_slug} 不在支持列表中")
        self.drone_model = drone_slug
        print(f"已设置无人机型号：{drone_slug}")

    # 按中心坐标和半径查询。传入 output_file 时导出结果，空字符串表示自动命名。
    def crawl(self, lat=None, lng=None, radius=None, output_file=None):
        lat = DEFAULT_LAT if lat is None else lat
        lng = DEFAULT_LNG if lng is None else lng
        radius = DEFAULT_RADIUS if radius is None else radius
        if not -90 < lat < 90 or not -180 <= lng <= 180:
            raise ValueError("中心纬度须在 -90 和 90 之间，经度须在 -180 到 180 之间")
        if not isfinite(radius) or radius <= 0:
            raise ValueError("查询半径必须是大于 0 的有限值")

        # 大疆接口接收矩形左上角和右下角，由查询中心与半径换算。
        result = self._query_rectangle(*latlng_to_rectangle(lat, lng, radius))
        if output_file is not None:
            self._save_geojson(result, "point", output_file)
        return result

    def crawl_point(self, lat=None, lng=None, radius=None, output_file=None):
        result = self.crawl(lat=lat, lng=lng, radius=radius)
        self._save_result(result, "point", output_file)
        return result

    def _query_rectangle(self, top, left, bottom, right):
        params = {
            "ltlat": top,
            "ltlng": left,
            "rblat": bottom,
            "rblng": right,
            "zones_mode": self.zones_mode,
            "drone": self.drone_model,
            "level": self.levels,
        }
        response = self._make_request(self.api_url, params=params)
        features = parse_dji_response(response.json())
        print(f"查询完成，获取 {len(features)} 个飞行限制区")
        return _feature_collection(features)

    # 保存完整的 GeoJSON 要素集合，并在终端显示文件路径。
    def _save_geojson(self, result, mode, filename):
        if not filename:
            filename = f"dji_{mode}_{datetime.now():%Y%m%d_%H%M%S_%f}.geojson"
        path = Path(filename)
        if path.suffix.lower() != ".geojson":
            path = path.with_name(path.name + ".geojson")
        saved_path = self._save_json(result, path)
        print(f"GeoJSON 已保存到 {saved_path}")

    # 用一次数据库连接查找省、市、县边界，查询完成后关闭连接。
    def _get_region_bounds_from_db(self, region_name):
        with closing(self._get_db_connection()) as connection:
            return find_region(connection, region_name)

    # 根据区域名称和入库设置确定采集边界，找不到范围时报错。
    def _get_region(self, region_name, save_to_db):
        region_name = region_name.strip()
        if not region_name:
            raise ValueError("请输入区域名称或区划编码")
        # 预设区域支持配置键和显示名称，例如 china 与中国。
        preset = self.region_config.get(region_name)
        if preset is None:
            preset = next(
                (region for region in self.region_config.values() if region.get("name") == region_name),
                None,
            )

        # 导出文件且命中预设时可直接查询接口。其他情况先查询数据库边界。
        if preset is not None and not save_to_db:
            return preset

        region = self._get_region_bounds_from_db(region_name)
        if region is not None:
            return region
        if preset is not None:
            return preset
        raise ValueError(f"找不到区域边界：{region_name}，请检查 jc_sheng、jc_shi、jc_xian 或 regions.json")

    # 按配置将本批次要素写入目标表，并返回实际入库条数。
    def _save_flyzones_to_db(self, features, region_info=None):
        # 只有启用入库且采集到数据时，才打开用于替换目标表的连接。
        if not self.save_to_db or not features:
            return 0
        if not self.db_table:
            raise ValueError("请配置禁飞区入库表名 db_table")

        with closing(self._get_db_connection()) as connection:
            count = replace_flyzones(connection, self.db_table, features, region_info or {})
        print(f"成功入库 {count} 条禁飞区数据，目标表：{self.db_table}")
        return count

    def _save_result(self, result, mode, output_file, region_info=None):
        if self.save_to_db and output_file is None:
            self._save_flyzones_to_db(result["features"], region_info)
        else:
            self._save_geojson(result, mode, output_file)

    # 分网格查询行政区。全部网格成功后写入数据库或导出 GeoJSON。
    def crawl_region(self, region_name=DEFAULT_REGION, grid_size_km=None, output_file=None):
        if grid_size_km is not None and (not isfinite(grid_size_km) or grid_size_km <= 0):
            raise ValueError("网格边长必须是大于 0 的有限值")

        save_to_db = self.save_to_db and output_file is None
        region = self._get_region(region_name, save_to_db)
        region = {"name": region_name, **region}
        return self._crawl_grids(region, grid_size_km, output_file, "region")

    def crawl_bounds(self, west, south, east, north, grid_size_km=None, output_file=None):
        region = {
            "name": "自定义范围", "lng_min": west, "lat_min": south,
            "lng_max": east, "lat_max": north,
        }
        return self._crawl_grids(region, grid_size_km, output_file, "bounds")

    def _crawl_grids(self, region, grid_size_km, output_file, mode):
        label = region["name"]
        if grid_size_km is None:
            grid_size_km = region.get("grid_size_km", DEFAULT_GRID_SIZE_KM)
        # 命令行边长以千米为单位，网格计算和单点查询以米为单位。
        grid_size_m = grid_size_km * 1000
        south, north = region["lat_min"], region["lat_max"]
        west, east = region["lng_min"], region["lng_max"]
        if mode == "bounds":
            grids = generate_grid_rectangles(west, south, east, north, grid_size_m)
            query_grid = self._query_rectangle
        else:
            points = generate_grid_points(south, north, west, east, grid_size_m)
            grids = [(lat, lng) for lat, lng, _ in points]
            query_grid = partial(self.crawl, radius=grid_size_m / 2)

        print(f"开始采集 {label}，网格边长 {grid_size_km} 千米")
        unique_features = {}
        total_features = 0
        fail_count = 0
        last_error = None
        for index, coordinates in enumerate(grids, 1):
            position = ", ".join(f"{value:.4f}" for value in coordinates)
            print(f"[{index}/{len(grids)}] 查询网格 ({position})")
            try:
                result = query_grid(*coordinates)
                features = result["features"]
                total_features += len(features)
                # 相邻矩形可能返回同一限制区，按 area_id 保留首次出现的要素。
                for feature in features:
                    area_id = feature["properties"].get("area_id")
                    if area_id is None:
                        raise ValueError("飞行限制区数据缺少 area_id")
                    unique_features.setdefault(area_id, feature)
            except (RuntimeError, ValueError) as exc:
                fail_count += 1
                last_error = exc
                print(f"网格 {index} 查询失败：{exc}")

        success_count = len(grids) - fail_count
        print(f"网格汇总：成功 {success_count}，失败 {fail_count}，共获取 {len(unique_features)} 个禁飞区")
        # 只有完整批次才写入数据库或导出文件。
        if fail_count:
            raise RuntimeError(f"{label} 有 {fail_count} 个网格失败：{last_error}") from last_error

        result = _feature_collection(list(unique_features.values()))
        result["metadata"] = {
            "region": label,
            "grid_size_km": grid_size_km,
            "total_grids": len(grids),
            "success_grids": success_count,
            "fail_grids": fail_count,
            "total_features_before_dedup": total_features,
            "total_features_after_dedup": len(unique_features),
        }
        self._save_result(result, mode, output_file, region)
        return result
