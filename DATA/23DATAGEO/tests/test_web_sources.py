"""验证在线数据适配器使用正确的请求并复用已校验的缓存。"""

import json
from io import BytesIO
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from zipfile import ZipFile

import pytest
import shapefile
from requests import Response

from datageo.config import Settings
from datageo.core.workflow import run_configured_source
from datageo.sources.catalog import load_sources
from datageo.sources.geojson import read_geojson


PROJECT = Path(__file__).resolve().parents[1]


def _write_catalog(tmp_path, **fields):
    catalog = tmp_path / "sources.json"
    catalog.write_text(json.dumps({"sources": [fields]}), encoding="utf-8")
    return catalog


def run_source(tmp_path, source_id, get, *, refresh=False, catalog=PROJECT / "sources.web.json"):
    source, = load_sources(catalog, [source_id])
    settings = Settings(tmp_path / "cache", tmp_path / "output", "", "", (1, 1))
    return run_configured_source(get, settings, source, settings.output_dir, refresh=refresh)


class ResponseSession:
    def __init__(self, respond):
        self.respond = respond
        self.urls = []

    def get(self, url, **_kwargs):
        self.urls.append(url)
        response = Response()
        response.status_code = 200
        response._content = self.respond(url)
        response._content_consumed = True
        return response


def test_overpass_rejects_remarks_and_preserves_cache(tmp_path):
    catalog = tmp_path / "sources.json"
    catalog.write_text(json.dumps({"sources": [{
        "id": "beijing-roads", "provider": "overpass", "format": "osm-xml", "layer": "road",
        "region": "beijing", "bbox": [116.394, 39.904, 116.399, 39.908], "country_code": "CN",
        "url": "https://overpass.example/api/interpreter",
    }]}), encoding="utf-8")
    osm = (PROJECT / "data/samples/sample.osm").read_bytes()
    session = ResponseSession(lambda url: osm)
    result = run_source(tmp_path, "beijing-roads", session, catalog=catalog)
    query, = parse_qs(urlsplit(session.urls[0]).query)["data"]
    assert 'way["highway"](39.904,116.394,39.908,116.399)' in query
    assert "(._;>>;)" in query
    manifest = json.loads((result / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["provider"] == "overpass"
    assert manifest["files"]["line/road.geojson"] > 0
    assert "?" not in manifest["source_url"]

    session.respond = lambda url: b"<osm><remark>runtime error</remark></osm>"
    with pytest.raises(ValueError, match="runtime error"):
        run_source(tmp_path, "beijing-roads", session, refresh=True, catalog=catalog)
    result = run_source(tmp_path, "beijing-roads", session, catalog=catalog)
    assert (result / "line/road.geojson").is_file()
    assert len(session.urls) == 2


def test_geoboundaries_resolves_download_and_maps_fields(tmp_path):
    api_url = "https://www.geoboundaries.org/api/current/gbOpen/CHN/ADM1/"
    download_url = "https://download.example/area.geojson"
    feature = {
        "type": "Feature",
        "properties": {"shapeID": "province-one", "shapeName": "样例省"},
        "geometry": {"type": "Polygon", "coordinates": [[[110, 30], [111, 30], [110, 31], [110, 30]]]},
    }
    responses = {api_url: {"gjDownloadURL": download_url}, download_url: feature}
    session = ResponseSession(lambda url: json.dumps(responses[url]).encode())
    catalog = _write_catalog(
        tmp_path, id="geoboundaries-cn-provinces", provider="geoboundaries", format="geojson", region="china",
        layer="admin", url=api_url, country_code="CN", admin_level="province", id_field="shapeID",
        property_map={"name": "shapeName"},
    )
    output = run_source(tmp_path, "geoboundaries-cn-provinces", session, catalog=catalog)
    _, features = read_geojson(output / "polygon/province.geojson")
    assert features[0]["id"] == "province-one"
    assert features[0]["properties"]["name"] == features[0]["properties"]["shapeName"] == "样例省"
    run_source(tmp_path, "geoboundaries-cn-provinces", session, catalog=catalog)
    assert session.urls == [api_url, download_url]


def test_geonames_country_filter(tmp_path):
    archive = BytesIO()
    with ZipFile(archive, "w") as zip_file:
        rows = [
            ["1", "聊城", "Liaocheng", "", "36.45", "116.00", "P", "PPLA2", "CN"],
            ["2", "别国聚落", "", "", "35", "135", "P", "PPL", "JP"],
            ["3", "东昌湖", "", "", "36.43", "115.98", "H", "LK", "CN"],
        ]
        zip_file.writestr("CN.txt", "\n".join("\t".join(row) for row in rows))
    session = ResponseSession(lambda url: archive.getvalue())
    catalog = _write_catalog(
        tmp_path, id="geonames-cn-places", provider="geonames", format="geonames-zip",
        region="china", layer="place", country_code="CN", url="https://download.geonames.org/export/dump/CN.zip",
    )
    output = run_source(tmp_path, "geonames-cn-places", session, catalog=catalog)
    _, features = read_geojson(output / "point/place.geojson")
    assert [(feature["id"], feature["geometry"]["coordinates"]) for feature in features] == [("1", [116, 36.45])]


def test_geofabrik_zip_reads_matching_layers_and_split_files(tmp_path):
    archive = BytesIO()
    with ZipFile(archive, "w") as zip_file:
        for index in (1, 2):
            stem = tmp_path / f"gis_osm_roads_free_{index}"
            with shapefile.Writer(str(stem), shapeType=shapefile.POLYLINE) as writer:
                writer.field("osm_id", "C")
                writer.field("fclass", "C")
                writer.line([[[116, 36], [117, 36 + index / 10]]])
                writer.record("123", "cycleway")
            for suffix in (".shp", ".shx", ".dbf"):
                member = stem.with_suffix(suffix)
                zip_file.write(member, "maps/" + member.name)
    session = ResponseSession(lambda url: archive.getvalue())
    output = run_source(tmp_path, "geofabrik-shandong-shp", session)
    _, features = read_geojson(output / "line/road.geojson")
    assert len({feature["id"] for feature in features}) == 2
    assert all(feature["properties"]["road_class"] == "cycleway" for feature in features)
    manifest = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["files"] == {"line/road.geojson": 2}
    assert "admin" in manifest["missing_layers"]


def test_poi86_file_import_records_source_page(tmp_path):
    page = "https://www.poi86.com/poi/amap/city/371500.html"
    (tmp_path / "points.csv").write_text("id,name,wgs84_lon,wgs84_lat\n1,东昌湖,115.98,36.43\n", encoding="utf-8")
    catalog = _write_catalog(
        tmp_path, id="poi86-liaocheng-poi", provider="poi86", format="csv", region="liaocheng",
        layer="poi", path="points.csv", source_page=page,
    )
    session = ResponseSession(lambda url: pytest.fail(f"意外的网络请求 {url}"))
    output = run_source(tmp_path, "poi86-liaocheng-poi", session, catalog=catalog)
    manifest = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["source_page"] == page
    assert manifest["files"] == {"point/poi.geojson": 1}
