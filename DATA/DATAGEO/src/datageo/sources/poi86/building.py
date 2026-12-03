"""POI86 建筑字段映射。"""

FIELDS = {
    "building_type": ("building_type", "building", "建筑类型"),
    "height_m": ("height_m", "height", "建筑高度", "高度"),
    "levels": ("levels", "building:levels", "floor", "楼层"),
    "building_use": ("building_use", "building:use", "建筑用途"),
    "material": ("material", "building:material", "建筑材质"),
    "address": ("address", "addr:full", "地址"),
}
