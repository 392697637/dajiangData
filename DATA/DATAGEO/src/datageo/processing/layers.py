"""定义公开地理要素图层与 OSM 标签规则。"""

GEOMETRIES = ("point", "line", "polygon")
LAYERS = ("admin", "building", "road", "railway", "water", "landuse")

RAILWAY_TYPES = {
    "rail", "light_rail", "subway", "tram", "narrow_gauge", "monorail", "funicular",
    "miniature", "preserved", "construction", "disused", "abandoned",
}
WATERWAY_TYPES = {"river", "stream", "canal", "ditch", "drain", "tidal_channel"}

POINT_KEYS = {"building": ("building",)}
LINE_KEYS = {"road": ("highway",), "railway": ("railway",), "water": ("waterway",)}
AREA_KEYS = {"building": ("building",), "water": ("natural", "waterway", "landuse"), "landuse": ("landuse",)}


# 为 Osmium 预筛选指定几何类型的候选对象键，具体标签值在 Python 中匹配。
def layer_keys(layers, categories):
    keys = set()
    area_keys = set()
    for layer in layers:
        if "point" in categories:
            keys.update(POINT_KEYS.get(layer, ()))
        if "line" in categories:
            keys.update(LINE_KEYS.get(layer, ()))
        if "polygon" in categories:
            area_keys.update(AREA_KEYS.get(layer, ()))
    return keys | area_keys, area_keys


# 按几何类型选取要素所属的图层，闭合道路仍可作为线输出。
def matching_layers(tags, geometry_type, layers):
    if geometry_type == "point":
        if "building" in layers and tags.get("building") not in (None, "", "no"):
            yield "building"
        return

    if geometry_type == "line":
        if tags.get("area") == "yes":
            return
        if "road" in layers and tags.get("highway") not in (None, "", "no"):
            yield "road"
        if "railway" in layers and tags.get("railway") in RAILWAY_TYPES:
            yield "railway"
        if "water" in layers and tags.get("waterway") in WATERWAY_TYPES:
            yield "water"
        return

    if tags.get("area") == "no":
        return
    if "building" in layers and tags.get("building") not in (None, "", "no"):
        yield "building"
    if "water" in layers and (tags.get("natural") == "water" or tags.get("waterway") == "riverbank"
                              or tags.get("landuse") == "reservoir"):
        yield "water"
    if "landuse" in layers and tags.get("landuse") not in (None, "", "no"):
        yield "landuse"
