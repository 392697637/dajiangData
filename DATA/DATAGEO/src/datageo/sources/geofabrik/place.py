"""提取带名称的聚落、山峰等地名点。"""

TAG_KEYS = {"point": ("place", "natural")}


def matches(tags, _geometry):
    """识别 OSM 地名点。"""
    return bool(tags.get("name") or tags.get("name:zh")) and (
        tags.get("place") not in (None, "", "no") or tags.get("natural") in {"peak", "volcano", "saddle"}
    )
