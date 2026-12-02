"""调用大疆接口执行单点查询和网格采集，汇总区域结果后按配置入库。"""

from contextlib import closing
from math import isfinite

from ..config import DEFAULT_LAT, DEFAULT_LNG, DEFAULT_RADIUS
from .base import BaseCrawler
from .geo import generate_grid_points, latlng_to_rectangle, parse_dji_response
from .storage import find_region, replace_flyzones


def _feature_collection(features):
    """将要素封装成单点和批量模式共用的 EPSG:4326 GeoJSON 要素集合。"""
    return {
        "type": "FeatureCollection",
        "features": features,
        "crs": {
            "type": "name",
            "properties": {"name": "urn:ogc:def:crs:EPSG::4326"},
        },
    }


class DJIFlySafeCrawler(BaseCrawler):
    """按机型查询大疆飞行限制区，支持单点查询和行政区批量采集。"""

    def __init__(self, config):
        """初始化接口地址、默认机型、筛选级别和区域预设。"""
        super().__init__(config)
        self.api_url = config["api_url"]
        self.drones_api_url = config["drones_api_url"]
        self.params = config.get("params", {})
        self.drone_model = self.params.get("default_drone", "dji-mavic-3")
        self.zones_mode = self.params.get("zones_mode", "flysafe_website")
        self.levels = self.params.get("levels", "0,1,2,3,7,8,10")
        self.drones_list = None
        self.region_config = config.get("region_config", {})

    def get_drones_list(self, force_refresh=False):
        """获取并缓存支持的机型列表，可用 force_refresh 强制重新请求。"""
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

    def list_drones(self):
        """在终端列出支持的机型及命令行使用的型号标识。"""
        drones = self.get_drones_list()
        if not drones:
            print("无法获取无人机型号列表")
            return
        for index, drone in enumerate(drones, 1):
            print(f"{index:2d}. {drone['name']} ({drone['slug']})")

    def set_drone_model(self, drone_slug):
        """检查并更新当前机型，机型未列出时提示后继续使用传入值。"""
        drones = self.get_drones_list()
        if drones and not any(drone.get("slug") == drone_slug for drone in drones):
            print(f"警告：无人机型号 {drone_slug} 不在支持列表中")
        self.drone_model = drone_slug
        print(f"已设置无人机型号：{drone_slug}")

    def crawl(self, lat=None, lng=None, radius=None, output_file=None):
        """按中心坐标和半径查询，返回 GeoJSON FeatureCollection。"""
        lat = DEFAULT_LAT if lat is None else lat
        lng = DEFAULT_LNG if lng is None else lng
        radius = DEFAULT_RADIUS if radius is None else radius
        if not -90 < lat < 90 or not -180 <= lng <= 180:
            raise ValueError("中心纬度须在 -90 和 90 之间，经度须在 -180 到 180 之间")
        if not isfinite(radius) or radius <= 0:
            raise ValueError("查询半径必须是大于 0 的有限值")

        # 大疆接口接收矩形左上角和右下角，由查询中心与半径换算。
        top, left, bottom, right = latlng_to_rectangle(lat, lng, radius)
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
        result = _feature_collection(features)
        if output_file:
            self._save_json(result, output_file)
        print(f"查询完成，获取 {len(features)} 个飞行限制区")
        return result

    def _get_region_bounds_from_db(self, region_name):
        """用一次数据库连接查找省市边界，查询完成后关闭连接。"""
        with closing(self._get_db_connection()) as connection:
            return find_region(connection, region_name)

    def _get_region(self, region_name):
        """根据区域名称和入库设置确定采集边界，找不到范围时报错。"""
        # 预设区域支持配置键和显示名称，例如 china 与中国。
        preset = self.region_config.get(region_name)
        if preset is None:
            preset = next(
                (region for region in self.region_config.values() if region.get("name") == region_name),
                None,
            )

        # 只采集且命中预设时可直接查询接口。其他情况先查询数据库边界。
        if preset is not None and not self.save_to_db:
            return preset

        region = self._get_region_bounds_from_db(region_name)
        if region is not None:
            return region
        if preset is not None:
            return preset
        raise ValueError(f"找不到区域边界：{region_name}，请检查 jc_sheng、jc_shi 或 REGION_CONFIG")

    def _save_flyzones_to_db(self, features, region_info=None):
        """按配置将本批次要素写入目标表，并返回实际入库条数。"""
        # 只有启用入库且采集到数据时，才打开用于替换目标表的连接。
        if not self.save_to_db or not features:
            return 0
        if not self.db_table:
            raise ValueError("请配置禁飞区入库表名 db_table")

        with closing(self._get_db_connection()) as connection:
            count = replace_flyzones(connection, self.db_table, features, region_info or {})
        print(f"成功入库 {count} 条禁飞区数据，目标表：{self.db_table}")
        return count

    def crawl_region(self, region_name="中国", grid_size_km=1000):
        """分网格查询行政区。全部网格成功且结果非空时才更新目标表。"""
        if grid_size_km is not None and (not isfinite(grid_size_km) or grid_size_km <= 0):
            raise ValueError("网格边长必须是大于 0 的有限值")

        region = self._get_region(region_name)
        label = region.get("name", region_name)
        if grid_size_km is None:
            grid_size_km = region.get("grid_size_km", 1000)
        # 命令行边长以千米为单位，网格计算和单点查询以米为单位。
        grid_size_m = grid_size_km * 1000
        points = generate_grid_points(
            region["lat_min"], region["lat_max"], region["lng_min"], region["lng_max"], grid_size_m
        )

        print(f"开始采集 {label}，网格边长 {grid_size_km} 千米")
        unique_features = {}
        total_features = 0
        fail_count = 0
        last_error = None
        for lat, lng, index in points:
            print(f"[{index}/{len(points)}] 查询网格中心 ({lat:.4f}, {lng:.4f})")
            try:
                result = self.crawl(lat=lat, lng=lng, radius=grid_size_m / 2)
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

        success_count = len(points) - fail_count
        print(f"网格汇总：成功 {success_count}，失败 {fail_count}，共获取 {len(unique_features)} 个禁飞区")
        # 汇总所有网格后再判断本批次是否完整，只有完整批次才会进入入库步骤。
        if fail_count:
            raise RuntimeError(f"{label} 有 {fail_count} 个网格失败：{last_error}") from last_error

        result = _feature_collection(list(unique_features.values()))
        result["metadata"] = {
            "region": label,
            "grid_size_km": grid_size_km,
            "total_grids": len(points),
            "success_grids": success_count,
            "fail_grids": fail_count,
            "total_features_before_dedup": total_features,
            "total_features_after_dedup": len(unique_features),
        }
        self._save_flyzones_to_db(result["features"], region)
        return result
