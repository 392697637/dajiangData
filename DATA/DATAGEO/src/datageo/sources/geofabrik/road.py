"""道路、步道和环岛的几何类型和 OSM 标签规则。"""

TAG_KEYS = {"line": ("highway",)}


def matches(tags, _geometry):
    """识别有道路标记的线。"""
    return tags.get("highway") not in (None, "", "no")
