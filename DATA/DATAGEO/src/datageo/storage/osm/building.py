"""建筑节点、建筑轮廓的几何类型和 OSM 标签规则。"""

TAG_KEYS = {"point": ("building",), "polygon": ("building",)}


def matches(tags, _geometry):
    """识别有建筑标记的节点或面积。"""
    return tags.get("building") not in (None, "", "no")
