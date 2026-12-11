"""数据源读取、属性处理、几何分层和端到端转换测试。"""

import json

import shapefile

from datashp.core.coordinates import prj_for
from datashp.core.shapefile import LayerWriter
from datashp.core.workflow import convert_file
from datashp.processing.attributes import format_value, infer_field, safe_field_names, truncate_text
from datashp.processing.geojson_features import collect_features
from datashp.processing.layers import GEOMETRIES, categorize
from datashp.sources.geojson import read_geojson


SAMPLE = {
    "type": "FeatureCollection",
    "features": [
        {"type": "Feature", "geometry": {"type": "Point", "coordinates": [113.4, 34.8]},
         "properties": {"名称": "郑州", "人口": 1000000, "面积": 7446.2, "启用": True}},
        {"type": "Feature", "geometry": {"type": "Point", "coordinates": [113.5, 34.9]},
         "properties": {"名称": "洛阳", "人口": 700000, "面积": 15230.0, "启用": False}},
        {"type": "Feature", "geometry": {"type": "LineString", "coordinates": [[113.4, 34.8], [113.5, 34.9]]},
         "properties": {"道路": "科学大道"}},
        {"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [
            [[113.4, 34.8], [113.5, 34.8], [113.5, 34.9], [113.4, 34.9], [113.4, 34.8]]
        ]}, "properties": {"地块": "高新"}},
    ],
}


class StubSettings:
    encoding = "utf-8"
    crs = "wgs84"
    max_text_bytes = 254


def test_safe_field_names_ascii_and_dedup():
    names = safe_field_names(["名称", "人口", "name", "NAME"])
    assert names["名称"] == "F1"
    assert names["人口"] == "F2"
    assert names["name"] == "NAME"
    assert names["NAME"] == "NAME2"


def test_infer_field_types():
    assert infer_field([1, 2, 3])["type"] == "N"
    assert infer_field([1.2, 2])["type"] == "N"
    assert infer_field(["甲", "乙"])["type"] == "C"
    assert infer_field([None, ""])["type"] == "C"


def test_truncate_keeps_whole_characters():
    result = truncate_text("郑州你好", 6, "utf-8")
    assert result == "郑州"


def test_format_value_bool_and_number():
    assert format_value(True, {"type": "C", "size": 1, "decimal": 0}) == "Y"
    assert format_value("12.5", {"type": "N", "size": 18, "decimal": 6}) == 12.5


def test_categorize_all_geometry_types():
    assert categorize({"type": "Point", "coordinates": [0, 0]}) == "point"
    assert categorize({"type": "MultiPoint", "coordinates": []}) == "point"
    assert categorize({"type": "LineString", "coordinates": []}) == "line"
    assert categorize({"type": "MultiPolygon", "coordinates": []}) == "polygon"
    assert categorize(None) is None


def test_read_geojson_splits_features(tmp_path):
    source = tmp_path / "s.geojson"
    source.write_text(json.dumps(SAMPLE, ensure_ascii=False), encoding="utf-8")
    _, features = read_geojson(source)
    assert len(features) == 4

    seen = {}
    writer = StubWriter()
    collect_features(features, writer, list(GEOMETRIES))
    for category, feature in writer.rows:
        seen[category] = seen.get(category, 0) + 1
    assert seen == {"point": 2, "line": 1, "polygon": 1}


def test_layer_writer_end_to_end(tmp_path):
    writer = LayerWriter(tmp_path, StubSettings(), list(GEOMETRIES))
    for feature in SAMPLE["features"]:
        writer.add(categorize(feature["geometry"]), feature)
    layers = writer.finish()
    assert set(layers) == {"point", "line", "polygon"}
    assert layers["point"]["features"] == 2
    assert "F1" in [field["name"] for field in layers["point"]["fields"]]
    assert (tmp_path / "point.cpg").read_text() == "utf-8"


def test_prj_declaration():
    assert "WGS_1984" in prj_for("wgs84")
    assert "CGCS2000" in prj_for("cgcs2000")


def test_convert_file_end_to_end(tmp_path):
    source = tmp_path / "sample.geojson"
    source.write_text(json.dumps(SAMPLE, ensure_ascii=False), encoding="utf-8")
    out = tmp_path / "out"
    summary = convert_file(source, out, StubSettings())

    assert set(summary["layers"]) == {"point", "line", "polygon"}
    assert summary["layers"]["point"]["features"] == 2
    run = out / "sample"

    shp_path = next(run.rglob("point.shp"))
    reader = shapefile.Reader(str(shp_path), encoding="utf-8")
    assert len(reader.records()) == 2
    fields = [item[0] for item in reader.fields[1:]]
    assert "F1" in fields
    assert shp_path.with_suffix(".cpg").read_text() == "utf-8"
    assert "WGS_1984" in shp_path.with_suffix(".prj").read_text()

    manifest = json.loads(next(run.rglob("manifest.json")).read_text(encoding="utf-8"))
    assert manifest["encoding"] == "utf-8"
    assert manifest["crs"] == "wgs84"
    assert manifest["requested_geometries"] == ["point", "line", "polygon"]
    assert manifest["geometry_errors"] == 0


class StubWriter:
    def __init__(self):
        self.rows = []

    def add(self, category, feature):
        self.rows.append((category, feature))
