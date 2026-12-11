"""提取带设施或商业类别的 OSM 兴趣点。"""

TAG_KEYS = {"point": ("amenity", "shop", "tourism", "leisure", "office", "healthcare", "craft")}


def matches(tags, _geometry):
    """用设施或商户标签识别兴趣点。"""
    return any(tags.get(key) not in (None, "", "no") for key in TAG_KEYS["point"])
