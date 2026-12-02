"""定义 public.jc_sheng 的字段与省级记录。"""

from ..core.database import AdminTable


TABLE = AdminTable(
    prefix="sheng",
    description="基础-省数据",
    columns=(
        ("shengname", 24), ("shengid", 10), ("shengcode", 10), ("geom", None),
        ("wrj_sfky_table", 255), ("gis_dem_table", 255),
    ),
    managed_columns=("wrj_sfky_table", "gis_dem_table"),
    column_comments=(("gis_dem_table", "dem表"),),
)


# 组装省表字段，也用于市、县记录引用上级省份。
def fields(code, name):
    return {"shengcode": code, "shengid": "156" + code, "shengname": name}


# 将省级编码和名称转换成入库记录。
def make_record(code, name, parent_names):
    return fields(code, name)


# 从当次数据或现有省表获取上级省份信息。
def parent_fields(code, parent_names):
    province_code = code[:2] + "0000"
    return fields(province_code, parent_names["province"].get(province_code))
