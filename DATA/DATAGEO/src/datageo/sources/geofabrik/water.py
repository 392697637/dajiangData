"""水系中心线和水面的几何类型与 OSM 标签规则。"""

TAG_KEYS = {"line": ("waterway",), "polygon": ("natural", "waterway", "landuse")}
WATERWAY_TYPES = {"river", "stream", "canal", "ditch", "drain", "tidal_channel"}


def matches(tags, geometry):
    """按几何区分河流、沟渠等中心线和湖泊、河岸、水库等水面。"""
    if geometry == "line":
        return tags.get("waterway") in WATERWAY_TYPES
    return (
        tags.get("natural") == "water"
        or tags.get("waterway") == "riverbank"
        or tags.get("landuse") == "reservoir"
    )
