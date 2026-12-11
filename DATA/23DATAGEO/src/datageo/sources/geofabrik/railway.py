"""轨道交通的几何类型和 OSM 标签规则。"""

TAG_KEYS = {"line": ("railway",)}
RAILWAY_TYPES = {
    "rail", "light_rail", "subway", "tram", "narrow_gauge", "monorail", "funicular",
    "miniature", "preserved", "construction", "disused", "abandoned",
}


def matches(tags, _geometry):
    """识别铁路、地铁、轻轨和有轨电车等轨道。"""
    return tags.get("railway") in RAILWAY_TYPES
