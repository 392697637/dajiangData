"""居住、工业、商业和农业用地的几何类型与 OSM 标签规则。"""

TAG_KEYS = {"polygon": ("landuse",)}


def matches(tags, _geometry):
    """识别有土地利用标记的面积。"""
    return tags.get("landuse") not in (None, "", "no")
