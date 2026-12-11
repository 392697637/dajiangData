"""检查实际 OSM 解析、分层输出、地区目录和下载缓存。"""

import json
from pathlib import Path
from unittest.mock import MagicMock, Mock

import pytest
from shapely.geometry import shape

from datageo import config
from datageo.config import Settings
from datageo.main import main
from datageo.processing.levels import boundary_level, load_level_map
from datageo.sources.geofabrik.client import download_extract, read_catalog


SAMPLE = Path(__file__).resolve().parents[1] / "data/samples/sample.osm"


# 同一清单从两个网站读取不同格式，并按实际几何分别生成成果。
def test_run_source_catalog(tmp_path, monkeypatch):
    import osmium

    pbf = tmp_path / "fixture.osm.pbf"
    with osmium.SimpleWriter(pbf) as writer:
        for item in osmium.FileProcessor(SAMPLE):
            writer.add(item)

    water = {"type": "FeatureCollection", "features": [{
        "type": "Feature", "id": "same-id", "properties": {"name": "水系", "layer": "website-label"},
        "geometry": {"type": "GeometryCollection", "geometries": [
            {"type": "LineString", "coordinates": [[110, 30], [111, 30]]},
            {"type": "Polygon", "coordinates": [[[110, 30], [111, 30], [110, 31], [110, 30]]]},
        ]},
    }]}
    urls = {
        "https://buildings.example/test.pbf": pbf.read_bytes(),
        "https://water.example/test.geojson": json.dumps(water).encode("utf-8"),
    }
    catalog = tmp_path / "sources.json"
    catalog.write_text(json.dumps({"sources": [
        {"id": "buildings", "region": "test", "layer": "building", "format": "osm-pbf", "url": next(iter(urls))},
        {"id": "water", "region": "test", "layer": "water", "format": "geojson", "url": list(urls)[1],
         "attribution": "Water provider", "provider": "poi86"},
    ]}), encoding="utf-8")
    session = MagicMock()

    def response_for(url, **kwargs):
        response = MagicMock()
        response.headers = {"Content-Length": str(len(urls[url]))}
        response.iter_content.return_value = iter([urls[url]])
        request = MagicMock()
        request.__enter__.return_value = response
        return request

    session.get.side_effect = response_for
    monkeypatch.setenv("DATAGEO_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setattr("datageo.cli.commands.requests.Session", lambda: session)
    session.__enter__.return_value = session
    output = tmp_path / "output"
    assert main(["run", "--config", str(catalog), "--output", str(output)]) == 0
    assert session.get.call_count == 2

    building_run, = (output / "buildings/test").iterdir()
    assert (building_run / "point/building.geojson").is_file()
    assert (building_run / "polygon/building.geojson").is_file()
    water_run, = (output / "water/test").iterdir()
    for category, suffix in [("line", "0"), ("polygon", "1")]:
        layer = json.loads((water_run / category / "water.geojson").read_text(encoding="utf-8"))
        assert layer["attribution"] == "Water provider"
        assert layer["features"][0]["properties"]["layer"] == "website-label"
        assert layer["features"][0]["id"] == f"same-id/{suffix}"
    manifest = json.loads((water_run / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["source_id"] == "water"
    assert manifest["files"] == {"line/water.geojson": 1, "polygon/water.geojson": 1}

    def with_failed_website(url, **kwargs):
        if url == next(iter(urls)):
            raise OSError("网站连接超时")
        return response_for(url, **kwargs)

    session.get.side_effect = with_failed_website
    retry_output = tmp_path / "retry"
    assert main(["run", "--config", str(catalog), "--output", str(retry_output), "--refresh"]) == 1
    assert list((retry_output / "water/test").glob("*/manifest.json"))
    assert not (retry_output / "buildings").exists()


# 检查数据库配置只在入库时生效，系统变量可以覆盖项目 .env。
def test_database_settings(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "PROJECT_ROOT", tmp_path)
    for key in ("HOST", "PORT", "NAME", "USER", "PASSWORD", "SCHEMA"):
        monkeypatch.delenv(f"DATAGEO_DB_{key}", raising=False)
    (tmp_path / ".env").write_text(
        "DATAGEO_DB_PORT=invalid\nDATAGEO_DB_NAME=geo\nDATAGEO_DB_USER=geo_writer\n"
        "DATAGEO_DB_PASSWORD='test${literal}'\n", encoding="utf-8",
    )
    assert config.load_settings().database is None
    with pytest.raises(ValueError, match="DATAGEO_DB_PORT"):
        config.load_settings(save_to_db=True)

    monkeypatch.setenv("DATAGEO_DB_PORT", "5433")
    settings = config.load_settings(save_to_db=True)
    assert settings.database == {
        "host": "127.0.0.1", "port": 5433, "dbname": "geo", "user": "geo_writer",
        "password": "test${literal}", "schema": "datageo",
    }


# 运行真实转换命令，检查同一县对应的三种几何及源地名点。
@pytest.mark.parametrize("index_options", [[], ["--disk-index"]])
def test_convert_sample(tmp_path, index_options):
    output = tmp_path / "行政区划成果"
    args = ["convert", "--input", str(SAMPLE), "--region", "sample", "--country-code", "CN",
            "--output", str(output), *index_options]
    assert main(args) == 0
    run, = (output / "sample").iterdir()
    assert list(output.glob(".node-index-*")) == []
    layers = ["point/county.geojson", "line/county.geojson", "polygon/county.geojson",
              "point/village.geojson", "line/township.geojson"]
    features = [json.loads((run / layer).read_text(encoding="utf-8"))["features"][0] for layer in layers]
    assert [feature["id"] for feature in features] == ["relation/20"] * 3 + ["node/9", "way/12"]
    county = shape(features[2]["geometry"])
    assert county.covers(shape(features[0]["geometry"]))
    assert county.boundary.equals(shape(features[1]["geometry"]))
    polygon = county if county.geom_type == "Polygon" else county.geoms[0]
    assert len(polygon.interiors) == 1
    assert features[3]["properties"]["level_source"] == "place"
    manifest = json.loads((run / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["files"] == {layer: 1 for layer in layers}
    assert manifest["relations_without_area"] == 1
    assert "OpenStreetMap" in manifest["attribution"]


# 从磁盘索引转换全部图层，检查点、闭合道路线、建筑关系和交叉图层。
def test_convert_all_layers(tmp_path):
    args = ["convert", "--input", str(SAMPLE), "--region", "sample", "--country-code", "CN",
            "--layer", "all", "--output", str(tmp_path), "--disk-index"]
    assert main(args) == 0
    run, = (tmp_path / "sample").iterdir()
    manifest = json.loads((run / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["requested_layers"] == ["admin", "building", "road", "railway", "water", "landuse", "place", "poi"]
    assert manifest["files"] == {
        "point/county.geojson": 1, "line/county.geojson": 1, "polygon/county.geojson": 1,
        "point/village.geojson": 1, "line/township.geojson": 1,
        "point/building.geojson": 1, "polygon/building.geojson": 2, "line/road.geojson": 1,
        "line/railway.geojson": 1, "line/water.geojson": 1, "polygon/water.geojson": 1,
        "polygon/landuse.geojson": 1, "point/place.geojson": 1,
    }
    assert manifest["geometry_errors"] == 0
    buildings = json.loads((run / "polygon/building.geojson").read_text(encoding="utf-8"))["features"]
    by_id = {feature["id"]: feature for feature in buildings}
    assert by_id["way/13"]["properties"]["tags"]["building:levels"] == "3"
    assert by_id["relation/22"]["geometry"]["type"] in {"Polygon", "MultiPolygon"}
    roads = json.loads((run / "line/road.geojson").read_text(encoding="utf-8"))["features"]
    assert shape(roads[0]["geometry"]).is_ring


# 图层、几何和行政级别可以组合筛选，行政级别不限制建筑。
def test_convert_selected_layers(tmp_path):
    args = ["convert", "--input", str(SAMPLE), "--region", "sample", "--country-code", "CN",
            "--layer", "admin", "--layer", "building", "--geometry", "polygon", "--level", "county",
            "--output", str(tmp_path)]
    assert main(args) == 0
    run, = (tmp_path / "sample").iterdir()
    manifest = json.loads((run / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["files"] == {"polygon/county.geojson": 1, "polygon/building.geojson": 2}


# 没有匹配的几何类型时，只记录空的成果清单。
def test_convert_layer_without_selected_geometry(tmp_path):
    args = ["convert", "--input", str(SAMPLE), "--region", "sample", "--layer", "road",
            "--geometry", "point", "--output", str(tmp_path)]
    assert main(args) == 0
    run, = (tmp_path / "sample").iterdir()
    manifest = json.loads((run / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["files"] == {}


# 行政级别保留原始数字，并允许按国家补充名称。
def test_levels_keep_native_codes_and_allow_country_mappings(tmp_path):
    file = tmp_path / "level-map.json"
    file.write_text('{"DE":{"4":"province"}}', encoding="utf-8")
    levels = load_level_map(file)
    assert boundary_level(10, "CN", levels) == ("village", "country_map")
    assert boundary_level(4, "DE", levels) == ("province", "country_map")
    assert boundary_level(8, "FR", levels) == ("admin_level_08", "admin_level")


# 模拟 Geofabrik 的目录响应，并通过真实 PBF 头验证缓存及失败回滚。
def test_catalog_and_download_keep_complete_cache(tmp_path):
    import osmium

    source_file = tmp_path / "source.osm.pbf"
    with osmium.SimpleWriter(source_file) as writer:
        for element in osmium.FileProcessor(SAMPLE):
            writer.add(element)
    source = source_file.read_bytes()
    settings = Settings(tmp_path / "cache", tmp_path / "output", "https://example.com/index.json",
                        "https://example.com/world.osm.pbf", (5, 10))
    response = Mock()
    response.json.return_value = {
        "features": [{"properties": {"id": "sample", "name": "样例", "parent": "asia",
                      "iso3166-1:alpha2": ["CN"], "urls": {"pbf": "https://example.com/sample.osm.pbf"}}}]
    }
    response.iter_content.return_value = iter([source])
    response.headers = {"Content-Length": str(len(source))}
    session = MagicMock()
    session.get.return_value.__enter__.return_value = response
    catalog = read_catalog(session, settings)
    region = catalog["sample"]
    assert (region.parent, region.country_code, catalog["world"].url) == ("asia", "CN", settings.planet_url)
    saved = download_extract(session, settings, region)
    assert saved.read_bytes() == source
    assert download_extract(session, settings, region) == saved
    assert session.get.call_count == 2
    response.iter_content.return_value = iter([source[:128]])
    with pytest.raises(OSError, match="字节数"):
        download_extract(session, settings, region, refresh=True)
    assert saved.read_bytes() == source
    assert list(settings.cache_dir.iterdir()) == [saved]
