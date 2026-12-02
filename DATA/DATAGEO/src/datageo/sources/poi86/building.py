"""POI86 建筑字段映射。"""

FIELDS = {
    "building_type": ("building_type", "building", "建筑类型"),
    "height_m": ("height_m", "height", "建筑高度", "高度"),
    "levels": ("levels", "building:levels", "floor", "楼层"),
}
