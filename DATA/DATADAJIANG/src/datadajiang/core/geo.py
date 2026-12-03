# -*- coding: utf-8 -*-
"""
大疆接口查询范围计算与 GeoJSON 几何处理。

此模块提供坐标转换和几何图形处理的工具函数，主要用于：
1. 角度与弧度转换
2. 将中心点和半径转换为矩形区域（用于API请求）
3. 将圆形转换为近似多边形（用于GeoJSON输出）
4. 根据shape类型创建GeoJSON几何对象

使用方式:
    from .geo import latlng_to_rectangle, create_geometry
"""

import math

try:
    from ..config import DJI_CONFIG
except Exception:
    DJI_CONFIG = {}


# 从配置映射中获取 key 的描述。
#
# 支持 int 或 str 类型的键查询，避免配置字典键类型不一致的问题。
def _get_description(mapping, key):
    if not isinstance(mapping, dict):
        return None
    if key in mapping:
        return mapping[key]
    if key is None:
        return None
    str_key = str(key)
    return mapping.get(str_key)


# 角度转弧度
#
# 将角度值转换为弧度值，用于三角函数计算。
#
# Args:
#     deg (float): 角度值
#
# Returns:
#     float: 弧度值
#
# Example:
#     >>> deg2rad(180)
#     3.141592653589793
def deg2rad(deg):
    return deg * (math.pi / 180.0)


# 生成网格中心点坐标
#
# 将指定矩形区域按网格大小分块，返回每个网格的中心点。
#
# Args:
#     lat_min (float): 最小纬度
#     lat_max (float): 最大纬度
#     lng_min (float): 最小经度
#     lng_max (float): 最大经度
#     grid_size_m (float): 网格边长（米）
#
# Returns:
#     list: [(lat, lng, index), ...]
def _grid_shape(lat_min, lat_max, lng_min, lng_max, grid_size_m):
    if not math.isfinite(grid_size_m) or grid_size_m <= 0:
        raise ValueError("网格边长必须是大于 0 的有限值")
    if not (-90 <= lat_min <= lat_max <= 90 and -180 <= lng_min <= lng_max <= 180):
        raise ValueError("区域边界的经纬度无效")

    # 使用区域平均纬度估算每一度经度对应的距离，据此计算列数。
    grid_size_km = grid_size_m / 1000.0
    avg_lat = (lat_min + lat_max) / 2
    lat_grid_count = int((lat_max - lat_min) * 111 / grid_size_km) + 1
    lng_grid_count = (
        int((lng_max - lng_min) * 111 * abs(math.cos(deg2rad(avg_lat))) / grid_size_km)
        + 1
    )

    lat_grid_count = max(lat_grid_count, 1)
    lng_grid_count = max(lng_grid_count, 1)

    print(
        "生成网格: {} × {} = {} 个中心点".format(
            lng_grid_count, lat_grid_count, lng_grid_count * lat_grid_count
        )
    )
    return lat_grid_count, lng_grid_count


def generate_grid_points(lat_min, lat_max, lng_min, lng_max, grid_size_m):
    lat_grid_count, lng_grid_count = _grid_shape(lat_min, lat_max, lng_min, lng_max, grid_size_m)
    # 取每格的中心。只分到一格时，中心就是整个范围的中点。
    lat_step = (lat_max - lat_min) / lat_grid_count
    lng_step = (lng_max - lng_min) / lng_grid_count

    points = []
    index = 1
    for lat_idx in range(lat_grid_count):
        for lng_idx in range(lng_grid_count):
            lat = lat_max - lat_idx * lat_step - lat_step / 2
            lng = lng_min + lng_idx * lng_step + lng_step / 2
            lat = max(lat_min, min(lat_max, lat))
            lng = max(lng_min, min(lng_max, lng))
            points.append((lat, lng, index))
            index += 1

    return points


def generate_grid_rectangles(west, south, east, north, grid_size_m):
    """把自定义范围切成接口所需的 (北, 西, 南, 东) 矩形。"""
    if not (-180 <= west < east <= 180 and -90 <= south < north <= 90):
        raise ValueError("自定义范围需要西侧经度小于东侧经度、南侧纬度小于北侧纬度，且经纬度有效")
    rows, columns = _grid_shape(south, north, west, east, grid_size_m)
    latitudes = [north - (north - south) * index / rows for index in range(rows)] + [south]
    longitudes = [west + (east - west) * index / columns for index in range(columns)] + [east]
    return [
        (latitudes[row], longitudes[column], latitudes[row + 1], longitudes[column + 1])
        for row in range(rows)
        for column in range(columns)
    ]


# 将矩形边界转换为天地图 mapBound 格式
#
# Returns:
#     str: "minx,miny,maxx,maxy"
def bounds_to_map_bound(lng_min, lat_min, lng_max, lat_max):
    return "{},{},{},{}".format(lng_min, lat_min, lng_max, lat_max)


# 将矩形边界转换为高德多边形搜索参数（左上|右下）
#
# Returns:
#     str: "ltlng,ltlat|rblng,rblat"
def bounds_to_amap_polygon(lng_min, lat_min, lng_max, lat_max):
    return "{},{}|{},{}".format(lng_min, lat_max, lng_max, lat_min)


# 将矩形边界转换为天地图多边形搜索参数（闭合坐标串）
#
# Returns:
#     str: "x1,y1,x2,y2,...,x1,y1"
def bounds_to_tianditu_polygon(lng_min, lat_min, lng_max, lat_max):
    coords = [
        (lng_min, lat_max),
        (lng_max, lat_max),
        (lng_max, lat_min),
        (lng_min, lat_min),
        (lng_min, lat_max),
    ]
    return ",".join("{},{}".format(lng, lat) for lng, lat in coords)


# 将中心点和半径转换为矩形区域
#
# 根据给定的中心点坐标和搜索半径，计算出一个矩形区域的边界坐标。
# 该矩形区域用于DJI禁飞区API的矩形查询参数。
#
# 计算原理:
# - 地球表面1度纬度约等于111公里
# - 经度的距离随纬度变化，需要乘以cos(lat)进行修正
#
# Args:
#     lat (float): 中心点纬度
#     lng (float): 中心点经度
#     radius_m (float): 搜索半径（米）
#
# Returns:
#     tuple: (ltlat, ltlng, rblat, rblng)
#         - ltlat: 左上角纬度
#         - ltlng: 左上角经度
#         - rblat: 右下角纬度
#         - rblng: 右下角经度
#
# Example:
#     >>> latlng_to_rectangle(34.72, 113.62, 50000)
#     (35.17045045, 112.87665583, 34.26954955, 114.36334417)
def latlng_to_rectangle(lat, lng, radius_m):
    radius_km = radius_m / 1000.0

    # 计算纬度方向的增量（1度 ≈ 111公里）
    delta_lat = radius_km / 111.0

    # 计算经度方向的增量（需要考虑纬度的影响）
    delta_lng = radius_km / (111.0 * abs(math.cos(deg2rad(lat))))

    # 计算矩形四个边界点的坐标
    ltlat = lat + delta_lat  # 左上角纬度
    ltlng = lng - delta_lng  # 左上角经度
    rblat = lat - delta_lat  # 右下角纬度
    rblng = lng + delta_lng  # 右下角经度

    return (ltlat, ltlng, rblat, rblng)


# 将圆形转换为近似多边形
#
# 将给定中心点和半径的圆形转换为一个36边的正多边形，用于GeoJSON输出。
# GeoJSON标准不支持圆形类型，因此需要转换为多边形。
#
# Args:
#     lat (float): 中心点纬度
#     lng (float): 中心点经度
#     radius_m (float): 半径（米）
#
# Returns:
#     dict: GeoJSON Polygon格式的几何对象
#
# Example:
#     >>> circle_to_polygon(34.72, 113.62, 1000)
#     {
#         "type": "Polygon",
#         "coordinates": [[[113.629, 34.72], ...]]
#     }
def circle_to_polygon(lat, lng, radius_m):
    # 存储多边形顶点
    points = []

    # 使用36个顶点近似圆形（每个顶点间隔10度）
    num_points = 36

    # 将半径从米转换为度数（1度纬度 ≈ 111000米）
    radius_deg = radius_m / 111000.0

    # 生成每个顶点的坐标
    for i in range(num_points):
        # 计算当前顶点的角度（弧度）
        angle = (2 * math.pi * i) / num_points

        # 计算经度偏移（需要考虑纬度影响）
        x = lng + radius_deg * math.cos(angle) / math.cos(deg2rad(lat))

        # 计算纬度偏移
        y = lat + radius_deg * math.sin(angle)

        # 添加顶点坐标
        points.append([x, y])

    # 闭合多边形（最后一个点等于第一个点）
    points.append(points[0])

    # 返回GeoJSON格式的Polygon对象
    return {"type": "Polygon", "coordinates": [points]}


# 根据shape类型创建GeoJSON geometry
#
# 根据DJI API返回的区域数据，创建对应的GeoJSON几何对象。
# 支持三种几何类型：多边形、圆形（转换为多边形）、点。
#
# API返回数据格式说明（根据实际返回数据）:
# {
#     "area_id": 1791,
#     "name": "Xinzheng Airport",
#     "type": 10,
#     "shape": 2,           // 0:点, 1:多边形, 2:圆形
#     "lat": 34.520638,
#     "lng": 113.841789,
#     "radius": 6000,       // 半径（米）
#     "polygon_points": null,
#     "sub_areas": [...]    // 子区域数组（可能包含多个多边形）
# }
#
# Args:
#     item (dict): DJI API返回的区域数据项
#
# Returns:
#     dict or None: GeoJSON几何对象，如果无法解析则返回None
def create_geometry(item):
    # 获取形状类型（0:点, 1:多边形, 2:圆形）
    shape_type = item.get("shape", 2)

    # 获取坐标和半径信息
    lat = item.get("lat")
    lng = item.get("lng")
    radius = item.get("radius")
    polygon_points = item.get("polygon_points")
    sub_areas = item.get("sub_areas")

    # 优先处理子区域（如果有子区域，使用子区域的几何信息）
    if sub_areas and isinstance(sub_areas, list) and len(sub_areas) > 0:
        geometries = []
        for sub_area in sub_areas:
            sub_shape = sub_area.get("shape", 1)
            sub_lat = sub_area.get("lat", lat)
            sub_lng = sub_area.get("lng", lng)
            sub_radius = sub_area.get("radius", radius)
            sub_points = sub_area.get("polygon_points")

            if sub_shape == 1 and sub_points:
                # 多边形子区域
                geometries.append({"type": "Polygon", "coordinates": sub_points})
            elif sub_shape == 2 and sub_lat is not None and sub_lng is not None and sub_radius:
                # 圆形子区域
                geometries.append(circle_to_polygon(sub_lat, sub_lng, sub_radius))

        if geometries:
            if len(geometries) == 1:
                return geometries[0]
            else:
                # 多个子区域，返回MultiPolygon
                return {
                    "type": "MultiPolygon",
                    "coordinates": [
                        g["coordinates"] for g in geometries if g["type"] == "Polygon"
                    ],
                }

    # 如果没有子区域或子区域为空，使用主区域的几何信息
    if shape_type == 1 and polygon_points:
        # 多边形类型：直接使用返回的多边形顶点
        return {"type": "Polygon", "coordinates": polygon_points}
    elif shape_type == 2 and lat is not None and lng is not None and radius:
        # 圆形类型：转换为近似多边形
        return circle_to_polygon(lat, lng, radius)
    elif lat is not None and lng is not None:
        # 点类型或其他未知类型：创建Point对象
        return {"type": "Point", "coordinates": [lng, lat]}

    # 如果无法解析，返回None
    return None


# 解析DJI禁飞区API响应数据
#
# 将DJI API返回的原始数据转换为GeoJSON格式的features列表。
#
# API响应格式:
# {
#     "code": 0,
#     "message": {"chinese": "成功", "english": "OK"},
#     "data": {
#         "areas": [...],  // 禁飞区数组
#         "country": "CN",
#         "lat": 34.523725,
#         "lng": 113.80879,
#         "radius": 28406
#     }
# }
#
# Args:
#     data (dict): DJI API返回的原始数据
#
# Returns:
#     list: GeoJSON features列表
def parse_dji_response(data):
    features = []

    if not isinstance(data, dict):
        raise ValueError("大疆接口返回了格式不正确的数据")
    code = data.get("code")
    if code not in (0, "0"):
        raise RuntimeError(f"大疆接口返回错误，code={code}，message={data.get('message')}")

    # 成功响应可以给出空 areas 列表。缺失列表属于响应格式错误。
    payload = data.get("data")
    if not isinstance(payload, dict) or not isinstance(payload.get("areas"), list):
        raise ValueError("大疆接口响应缺少 areas 列表")
    areas = payload["areas"]

    for item in areas:
        if not isinstance(item, dict):
            raise ValueError("大疆接口返回了格式不正确的飞行限制区")
        # 创建几何对象
        geometry = create_geometry(item)

        if geometry:
            # 构建属性字典
            properties = {
                "area_id": item.get("area_id"),
                "name": item.get("name"),
                "type": item.get("type"),
                "level": item.get("level"),
                "levelName": _get_description(
                    DJI_CONFIG.get("level_descriptions"), item.get("level")
                ),
                "typeName": _get_description(
                    DJI_CONFIG.get("type_descriptions"), item.get("type")
                ),
                "color": item.get("color"),
                "country": item.get("country"),
                "city": item.get("city"),
                "address": item.get("address"),
                "description": item.get("description"),
                "height": item.get("height"),
                "radius": item.get("radius"),
                "begin_at": item.get("begin_at"),
                "end_at": item.get("end_at"),
                "data_source": item.get("data_source"),
                "url": item.get("url"),
            }

            # 创建Feature对象
            feature = {
                "type": "Feature",
                "geometry": geometry,
                "properties": properties,
            }

            features.append(feature)

    return features
