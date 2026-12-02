"""天地图专用坐标与网格工具。"""
import math

def deg2rad(deg):
    """
    角度转弧度

    将角度值转换为弧度值，用于三角函数计算。

    Args:
        deg (float): 角度值

    Returns:
        float: 弧度值

    Example:
        >>> deg2rad(180)
        3.141592653589793
    """
    return deg * (math.pi / 180.0)


def generate_grid_points(lat_min, lat_max, lng_min, lng_max, grid_size_m):
    """
    生成网格中心点坐标

    将指定矩形区域按网格大小分块，返回每个网格的中心点。

    Args:
        lat_min (float): 最小纬度
        lat_max (float): 最大纬度
        lng_min (float): 最小经度
        lng_max (float): 最大经度
        grid_size_m (float): 网格边长（米）

    Returns:
        list: [(lat, lng, index), ...]
    """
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

    lat_step = (lat_max - lat_min) / lat_grid_count if lat_grid_count > 1 else 0
    lng_step = (lng_max - lng_min) / lng_grid_count if lng_grid_count > 1 else 0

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


def bounds_to_map_bound(lng_min, lat_min, lng_max, lat_max):
    """
    将矩形边界转换为天地图 mapBound 格式

    Returns:
        str: "minx,miny,maxx,maxy"
    """
    return "{},{},{},{}".format(lng_min, lat_min, lng_max, lat_max)


def bounds_to_tianditu_polygon(lng_min, lat_min, lng_max, lat_max):
    """
    将矩形边界转换为天地图多边形搜索参数（闭合坐标串）

    Returns:
        str: "x1,y1,x2,y2,...,x1,y1"
    """
    coords = [
        (lng_min, lat_max),
        (lng_max, lat_max),
        (lng_max, lat_min),
        (lng_min, lat_min),
        (lng_min, lat_max),
    ]
    return ",".join("{},{}".format(lng, lat) for lng, lat in coords)


def latlng_to_rectangle(lat, lng, radius_m):
    """
    将中心点和半径转换为矩形区域

    根据给定的中心点坐标和搜索半径，计算出一个矩形区域的边界坐标。
    该矩形区域用于DJI禁飞区API的矩形查询参数。

    计算原理:
    - 地球表面1度纬度约等于111公里
    - 经度的距离随纬度变化，需要乘以cos(lat)进行修正

    Args:
        lat (float): 中心点纬度
        lng (float): 中心点经度
        radius_m (float): 搜索半径（米）

    Returns:
        tuple: (ltlat, ltlng, rblat, rblng)
            - ltlat: 左上角纬度
            - ltlng: 左上角经度
            - rblat: 右下角纬度
            - rblng: 右下角经度

    Example:
        >>> latlng_to_rectangle(34.72, 113.62, 50000)
        (35.17045045, 112.87665583, 34.26954955, 114.36334417)
    """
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
