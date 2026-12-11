"""各数据来源共用的图层、几何类型和目标表。"""

GEOMETRIES = ("point", "line", "polygon")
LAYER_GEOMETRIES = {
    "admin": GEOMETRIES,
    "building": ("point", "polygon"),
    "road": ("line",),
    "railway": ("line",),
    "water": ("line", "polygon"),
    "landuse": ("polygon",),
    "place": ("point",),
    "poi": ("point",),
}
LAYERS = tuple(LAYER_GEOMETRIES)
JC_TABLES = {layer: f"jc_{layer}" for layer in LAYERS}
