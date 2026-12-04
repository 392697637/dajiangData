"""通过项目入口检查命令行帮助。"""

import json
import subprocess
import sys
from unittest.mock import MagicMock, Mock

import pytest

from datatiandi import main as cli
from datatiandi.core import region_cache
from datatiandi.core.crawler import TiandituPOICrawler


DONGCHANGFU = {
    "name": "东昌府区", "code": "371502", "level": "district", "grid_size_km": 2,
    "lat_min": 36.26, "lat_max": 36.72, "lng_min": 115.67, "lng_max": 116.25,
}

# 验证帮助包含查询范围、筛选和导出选项。
def test_cli_help():
    result = subprocess.run(
        [sys.executable, "-m", "datatiandi.main", "--help"],
        check=True,
        capture_output=True,
    )
    assert b"usage:" in result.stdout
    for flag in (b"--action", b"--bounds", b"--radius", b"--types", b"--project-id", b"--output-geojson"):
        assert flag in result.stdout


# 验证周边半径按米传入，分类编码筛选结果并输出 lonlat 点位。
def test_point_geojson_uses_radius_m_and_native_coordinates(monkeypatch, tmp_path):
    config = {**cli.TIANDITU_CONFIG, "api_key": "test-key", "output_dir": tmp_path}
    monkeypatch.setattr(cli, "TIANDITU_CONFIG", config)
    monkeypatch.setattr(cli, "setup_logging", Mock())
    search = Mock(return_value={
        "status": {"infocode": 1000}, "count": "2", "resultType": 1,
        "pois": [
            {"hotPointID": "school", "lonlat": "113.60,34.70", "typeCode": "160105"},
            {"hotPointID": "other", "lonlat": "113.62,34.72", "typeCode": "160100"},
        ],
    })
    monkeypatch.setattr(TiandituPOICrawler, "_search", search)
    save = Mock()
    monkeypatch.setattr(TiandituPOICrawler, "_save_pois_to_db", save)

    assert cli.main([
        "--lat", "34.72", "--lng", "113.62", "--radius", "1000", "--keywords", "大专院校",
        "--types", "160105", "--output-geojson", "schools",
    ]) == 0
    request = search.call_args.args[0]
    assert (request["queryType"], request["queryRadius"], request["dataTypes"]) == ("3", "1000", "160105")
    result = json.loads((tmp_path / "schools.geojson").read_text(encoding="utf-8"))
    assert result["type"] == "FeatureCollection"
    assert [feature["geometry"]["coordinates"] for feature in result["features"]] == [[113.60, 34.70]]
    save.assert_not_called()


# 验证配置中的项目 ID会生成项目专属表名，命令行项目 ID覆盖配置值。
def test_project_id_from_config_and_cli_override(monkeypatch, tmp_path):
    config = {**cli.TIANDITU_CONFIG, "api_key": "test-key", "output_dir": tmp_path, "project_id": "configured"}
    monkeypatch.setattr(cli, "TIANDITU_CONFIG", config)
    monkeypatch.setattr(cli, "setup_logging", Mock())
    search = Mock(return_value={"status": {"infocode": 1000}, "count": 0, "pois": []})
    monkeypatch.setattr(TiandituPOICrawler, "_search", search)

    created = []
    original = cli.TiandituPOICrawler

    class RecordingCrawler(original):
        def __init__(self, crawler_config):
            created.append(crawler_config.copy())
            super().__init__(crawler_config)

    monkeypatch.setattr(cli, "TiandituPOICrawler", RecordingCrawler)
    assert cli.main(["--lat", "34.72", "--lng", "113.62", "--output-geojson", "configured"]) == 0
    assert created[-1]["project_id"] == "configured"
    assert RecordingCrawler(created[-1]).db_table == "gis_poi_td_configured"

    assert cli.main([
        "--lat", "34.72", "--lng", "113.62", "--project-id", "from_cli", "--output-geojson", "override",
    ]) == 0
    assert created[-1]["project_id"] == "from_cli"
    assert RecordingCrawler(created[-1]).db_table == "gis_poi_td_from_cli"


# 验证项目 ID的字符约束，避免生成无法查询的表名。
def test_project_id_validation():
    parser = cli.build_parser()
    with pytest.raises(SystemExit) as error:
        parser.parse_args(["--project-id", "bad-id"])
    assert error.value.code == 2


# 验证省略范围时在初始化采集前提示区县参数。
def test_search_requires_a_scope(monkeypatch, capsys):
    setup = Mock()
    monkeypatch.setattr(cli, "setup_logging", setup)

    with pytest.raises(SystemExit) as error:
        cli.main([])
    assert error.value.code == 2
    assert "请用 --region 指定区县名称或编码" in capsys.readouterr().err
    setup.assert_not_called()


# 验证失败后可重试，成功后同区县和搜索词可复用本地结果。
def test_district_cache_reuses_successful_result(monkeypatch, tmp_path):
    config = {**cli.TIANDITU_CONFIG, "api_key": "test-key", "output_dir": tmp_path}
    monkeypatch.setattr(cli, "TIANDITU_CONFIG", config)
    monkeypatch.setattr(cli, "setup_logging", Mock())
    boundary = Mock(return_value=DONGCHANGFU)
    monkeypatch.setattr(TiandituPOICrawler, "_get_region_bounds_from_db", boundary)
    monkeypatch.setattr(TiandituPOICrawler, "_get_db_connection", MagicMock())
    monkeypatch.setattr(region_cache, "_load_saved_pois", Mock(return_value=None))
    poi = {"hotPointID": "point", "countyCode": "156371502", "lonlat": "115.98,36.45"}
    fetch = Mock(side_effect=[RuntimeError("配额不足"), (1, [poi]), (1, [])])
    save = Mock(return_value=1)
    monkeypatch.setattr(TiandituPOICrawler, "_fetch_grids", fetch)
    monkeypatch.setattr(TiandituPOICrawler, "_save_pois_to_db", save)

    assert cli.main(["--region", "聊城市东昌区"]) == 1
    boundary.assert_called_once_with("371502")
    save.assert_not_called()

    assert cli.main(["--region", "371502"]) == 0
    target_table = f"gis_poi_td_{config['region_project_ids']['371502']}"
    assert save.call_args.kwargs["table_name"] == target_table
    assert save.call_args.args[2]["grid_size_m"] == 2000
    config["api_key"] = ""
    args = ["--region", "371502", "--types", "学校", "--output-geojson", "schools.geojson"]
    assert cli.main(args) == 0
    assert fetch.call_count == 2
    result = json.loads((tmp_path / "schools.geojson").read_text(encoding="utf-8"))
    assert [feature["properties"] for feature in result["features"]] == [poi]

    config["api_key"] = "test-key"
    args = ["--region", "371502", "--keywords", "医院", "--output-geojson", "hospitals.geojson"]
    assert cli.main(args) == 0
    assert fetch.call_count == 3
    config["api_key"] = ""
    assert cli.main(args) == 0
    assert fetch.call_count == 3


# 验证区县表和旧表的匹配结果都跳过接口，旧表数据写入区县专表。
@pytest.mark.parametrize("legacy", [False, True])
def test_district_database_hit_skips_fetch(monkeypatch, tmp_path, legacy):
    config = {**cli.TIANDITU_CONFIG, "api_key": "", "output_dir": tmp_path, "project_id": None}
    crawler = TiandituPOICrawler(config)
    monkeypatch.setattr(crawler, "_get_region_bounds_from_db", Mock(return_value=DONGCHANGFU))
    monkeypatch.setattr(crawler, "_get_db_connection", MagicMock())
    poi = {"hotPointID": "point", "countyCode": "156371502"}
    stored = ([poi], {"region": "东昌府区", "keywords": "医院"})
    load = Mock(side_effect=[None, stored] if legacy else [stored])
    monkeypatch.setattr(region_cache, "_load_saved_pois", load)
    fetch, save = Mock(), Mock(return_value=1)
    monkeypatch.setattr(crawler, "_fetch_grids", fetch)
    monkeypatch.setattr(crawler, "_save_pois_to_db", save)

    result = crawler.crawl_region("聊城市东昌府区", keywords="医院")
    assert result["db_count"] == 1
    assert result["db_table"] == "gis_poi_td_371502_keywords"
    assert load.call_args_list[0].args[1] == "gis_poi_td_371502_keywords"
    fetch.assert_not_called()
    if legacy:
        assert load.call_args.args[1] == "gis_poi_td"
        assert save.call_args.kwargs["table_name"] == "gis_poi_td_371502_keywords"
    else:
        save.assert_not_called()


# 验证显式全国范围按 100 公里网格查询，按名称逐项搜索后去重入库。
def test_explicit_nationwide_defaults_to_database(monkeypatch):
    config = {**cli.TIANDITU_CONFIG, "api_key": "test-key"}
    monkeypatch.setattr(cli, "TIANDITU_CONFIG", config)
    monkeypatch.setattr(cli, "setup_logging", Mock())
    search = Mock(return_value={"status": {"infocode": 1000}, "count": 1, "pois": [{"hotPointID": "point"}]})
    save = Mock(return_value=1)
    monkeypatch.setattr(TiandituPOICrawler, "_search", search)
    monkeypatch.setattr(TiandituPOICrawler, "_save_pois_to_db", save)

    assert cli.main(["--region", "中国", "--types", "学校,医院"]) == 0
    assert search.call_count == 2 * 3416
    assert [call.args[0]["keyWord"] for call in search.call_args_list[:2]] == ["学校", "医院"]
    assert save.call_args.args[0] == [{"hotPointID": "point"}]
    assert save.call_args.args[2]["grid_size_m"] == 100000


# 验证网格翻页不超过接口允许的偏移量，并提示未取完的数据。
def test_pagination_stops_at_provider_offset_limit(monkeypatch, capsys):
    crawler = TiandituPOICrawler(cli.TIANDITU_CONFIG)
    page = [{"hotPointID": str(index)} for index in range(100)]
    search = Mock(return_value={"status": {"infocode": "1000"}, "count": "603", "pois": page})
    monkeypatch.setattr(crawler, "_search", search)

    result = crawler._fetch_pois_paged({"keyWord": "学校", "queryType": "10", "polygon": "example"})
    assert len(result) == 400
    assert [call.args[0]["start"] for call in search.call_args_list] == ["0", "100", "200", "300"]
    assert "结果可能截断" in capsys.readouterr().out


# 验证接口错误中止整批输出，避免覆盖之前的采集结果。
def test_bounds_error_stops_export(monkeypatch):
    config = {**cli.TIANDITU_CONFIG, "api_key": "test-key"}
    monkeypatch.setattr(cli, "TIANDITU_CONFIG", config)
    monkeypatch.setattr(cli, "setup_logging", Mock())
    search = Mock(side_effect=[
        {"status": {"infocode": 1000}, "count": 1, "pois": [{"hotPointID": "point"}]},
        {"status": {"infocode": 2003, "cndesc": "参数错误"}},
    ])
    monkeypatch.setattr(TiandituPOICrawler, "_search", search)
    save = Mock()
    monkeypatch.setattr(TiandituPOICrawler, "_save_pois_to_db", save)

    assert cli.main(["--bounds", "113.55", "34.65", "113.75", "34.80", "--grid-size-km", "10"]) == 1
    assert search.call_count == 2
    save.assert_not_called()
