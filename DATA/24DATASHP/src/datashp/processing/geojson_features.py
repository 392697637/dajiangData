"""将 GeoJSON 要素转换成 DATASHP 的点、线、面记录。"""

from .layers import categorize


# 逐要素交给 writer.add，按几何类别分流，返回解析异常计数。
def collect_features(features, writer, wanted_categories):
    geometry_errors = 0
    for feature in features:
        if not isinstance(feature, dict) or not feature.get("geometry"):
            geometry_errors += 1
            continue
        category = categorize(feature.get("geometry"))
        if category not in wanted_categories:
            continue
        props = feature.get("properties")
        if not isinstance(props, dict):
            props = {}
        writer.add(category, {"geometry": feature["geometry"], "properties": props})
    return {"geometry_errors": geometry_errors}
