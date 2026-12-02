"""定义 public.jc_xian 的字段与县级记录。"""

from ...core.database import CodedSpatialTable
from . import jc_sheng, jc_shi


TABLE = CodedSpatialTable(
    schema="public",
    name="jc_xian",
    code_field="xiancode",
    id_field="xianid",
    description="基础-县数据",
    columns=(
        ("xianid", 10), ("xiancode", 10), ("xianname", 24), ("shengcode", 10),
        ("shiid", 10), ("shicode", 10), ("shiname", 24), ("shengid", 10),
        ("shengname", 24), ("geom", None),
    ),
)
MUNICIPALITIES = {"11", "12", "31", "50"}


# 组装县及其上级区划字段，直辖市可以作为区县的上级市。
def make_record(code, name, parent_names):
    province = jc_sheng.parent_fields(code, parent_names)
    city_code = code[:4] + "00"
    city_name = parent_names["city"].get(city_code)
    if city_name is None and code[:2] in MUNICIPALITIES:
        city_code, city_name = province["shengcode"], province["shengname"]
    elif city_name is None and code[2:4] in {"00", "90"}:
        city_code = None

    return {
        "xiancode": code, "xianid": "156" + code, "xianname": name,
        **province, **jc_shi.fields(city_code, city_name),
    }
