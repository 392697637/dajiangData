"""天地图矩形搜索所需的经纬度网格及参数格式。"""

from math import cos, isfinite, radians


# 将西、南、东、北四条边界切成连续矩形，逐个生成天地图搜索参数。
def generate_grid_rectangles(west, south, east, north, grid_size_m):
    if not (-180 <= west < east <= 180 and -90 <= south < north <= 90):
        raise ValueError("矩形范围须满足西经度小于东经度、南纬度小于北纬度，且经纬度有效")
    if not isfinite(grid_size_m) or grid_size_m <= 0:
        raise ValueError("网格边长须为大于 0 的有限值")

    # 相邻矩形复用同一个角点，确保向接口传入的网格连续。
    rows = int((north - south) * 111_000 / grid_size_m) + 1
    columns = int((east - west) * 111_000 * cos(radians((south + north) / 2)) / grid_size_m) + 1
    latitudes = [north - (north - south) * index / rows for index in range(rows)] + [south]
    longitudes = [west + (east - west) * index / columns for index in range(columns)] + [east]
    grids = (
        (longitudes[column], latitudes[row + 1], longitudes[column + 1], latitudes[row])
        for row in range(rows)
        for column in range(columns)
    )
    return rows * columns, grids


# 将矩形边界转换为视野内搜索的 mapBound 参数。
def bounds_to_map_bound(lng_min, lat_min, lng_max, lat_max):
    """
    将矩形边界转换为天地图 mapBound 格式

    Returns:
        str: "minx,miny,maxx,maxy"
    """
    return "{},{},{},{}".format(lng_min, lat_min, lng_max, lat_max)


# 将矩形边界转换为天地图多边形搜索的闭合坐标串。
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
