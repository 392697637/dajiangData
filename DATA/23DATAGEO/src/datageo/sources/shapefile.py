"""将 Shapefile 几何和 DBF 属性逐条转换为 GeoJSON 要素。"""

from datetime import date


def shape_features(reader):
    for item in reader.iterShapeRecords():
        fields = {key: value.isoformat() if isinstance(value, date) else value
                  for key, value in item.record.as_dict().items()}
        geometry = item.shape.__geo_interface__ if item.shape.shapeType else None
        yield {"type": "Feature", "id": fields.get("id"), "geometry": geometry, "properties": fields}
