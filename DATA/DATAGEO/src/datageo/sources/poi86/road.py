"""POI86 道路字段映射。"""

FIELDS = {
    "road_class": ("road_class", "highway", "道路等级"),
    "route_ref": ("route_ref", "ref", "道路编号"),
    "surface": ("surface", "路面材质", "路面"),
    "oneway": ("oneway", "单行"),
    "maxspeed": ("maxspeed", "限速"),
    "bridge": ("bridge", "桥梁"),
    "tunnel": ("tunnel", "隧道"),
    "lanes": ("lanes", "车道数"),
    "width_m": ("width_m", "width", "道路宽度", "宽度"),
}
