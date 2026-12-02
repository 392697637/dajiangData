"""定义 public.jc_shi 的字段与市级记录。"""

from ..core.database import AdminTable
from .jc_sheng import parent_fields


TABLE = AdminTable(
    prefix="shi",
    description="基础-市数据",
    columns=(
        ("shiid", 10), ("shicode", 10), ("shiname", 30), ("shengcode", 10),
        ("shengid", 10), ("shengname", 24), ("geom", None),
    ),
)


# 组装市表字段，也用于县记录引用上级地市。
def fields(code, name):
    return {"shicode": code, "shiid": "156" + code if code else None, "shiname": name}


# 将地市及其所属省份转换成入库记录。
def make_record(code, name, parent_names):
    return {**fields(code, name), **parent_fields(code, parent_names)}
