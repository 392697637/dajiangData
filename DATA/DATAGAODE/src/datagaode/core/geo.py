"""高德矩形搜索所需的经纬度网格及参数格式。"""

from math import cos, isfinite, radians


# 将西、南、东、北四条边界切成连续矩形，逐个生成高德搜索参数。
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
        bounds_to_amap_polygon(longitudes[column], latitudes[row + 1], longitudes[column + 1], latitudes[row])
        for row in range(rows)
        for column in range(columns)
    )
    return rows * columns, grids


# 将矩形边界格式化为高德支持的左上、右下两个坐标对。
def bounds_to_amap_polygon(lng_min, lat_min, lng_max, lat_max):
    return f"{lng_min:.6f},{lat_max:.6f}|{lng_max:.6f},{lat_min:.6f}"
