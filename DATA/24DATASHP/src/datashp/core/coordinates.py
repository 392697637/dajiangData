"""定义目标坐标系和写出的 .prj 声明。"""

CRS_OPTIONS = ("wgs84", "cgcs2000")

# CGCS2000 与 WGS84 在城市规划尺度下米级等价，只声明投影不改坐标数值。
PRJ_WGS84 = (
    'GEOGCS["GCS_WGS_1984",DATUM["D_WGS_1984",'
    'SPHEROID["WGS_1984",6378137.0,298.257223563]],'
    'PRIMEM["Greenwich",0.0],UNIT["Degree",0.0174532925199433]]'
)
PRJ_CGCS2000 = (
    'GEOGCS["GCS_China_Geodetic_Coordinate_System_2000",'
    'DATUM["D_China_2000",SPHEROID["CGCS2000",6378137.0,298.257222101]],'
    'PRIMEM["Greenwich",0.0],UNIT["Degree",0.0174532925199433]]'
)
CRS_NOTE = "CGCS2000 与 WGS84 在此尺度下等价，仅 .prj 声明不同，坐标数值未改"


# 按配置返回 .prj 声明文本。
def prj_for(crs):
    return PRJ_CGCS2000 if crs == "cgcs2000" else PRJ_WGS84
