"""POI86 行政区划字段映射。"""

FIELDS = {
    "admin_code_cn": ("admin_code_cn", "adcode", "区划编码", "行政编号"),
    "parent_code": ("parent_code", "parent_adcode", "上级编号"),
    "level": ("level", "级别", "所属级别"),
    "representation": ("representation", "表现形式"),
}
