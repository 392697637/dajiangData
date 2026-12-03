"""覆盖单点查询、网格中心、区域去重和批次失败处理。"""

import json
import logging
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from datadajiang import main as cli
from datadajiang.config import DJI_CONFIG
from datadajiang.core.crawler import DJIFlySafeCrawler
from datadajiang.core.geo import generate_grid_points


# 验证单点查询将空列表保存为 GeoJSON，且数据库连接调用次数为零。
def test_point_query_exports_empty_result_without_database(monkeypatch, capsys, tmp_path):
    connection = Mock(side_effect=AssertionError("单点查询不连接数据库"))
    response = SimpleNamespace(json=lambda: {"code": 0, "data": {"areas": []}})
    monkeypatch.setattr(cli, "setup_logging", lambda: logging.getLogger("datadajiang.test"))
    monkeypatch.setattr(cli, "DJI_CONFIG", {**DJI_CONFIG, "output_dir": tmp_path})
    monkeypatch.setattr(DJIFlySafeCrawler, "_get_db_connection", connection)
    monkeypatch.setattr(DJIFlySafeCrawler, "_make_request", Mock(return_value=response))

    assert cli.main(["--lat", "34.72", "--lng", "113.62", "--radius", "5000"]) == 0
    saved, = tmp_path.glob("dji_point_*.geojson")
    result = json.loads(saved.read_text(encoding="utf-8"))
    assert result["type"] == "FeatureCollection"
    assert result["features"] == []
    output = capsys.readouterr().out
    assert "0 个飞行限制区" in output
    assert str(saved) in output
    connection.assert_not_called()


# 验证区域只分到一个网格时，查询点位于区域中心。
def test_small_region_uses_the_center_of_its_only_grid():
    points = generate_grid_points(34, 35, 113, 114, 1_000_000)

    assert points == [(34.5, 113.5, 1)]


# 验证关闭入库的区域采集默认保存文件，并保留编号为 0 的去重结果。
def test_read_only_region_exports_preset_result(monkeypatch, tmp_path):
    config = {**DJI_CONFIG, "save_to_db": False, "output_dir": tmp_path}
    crawler = DJIFlySafeCrawler(config)
    response = SimpleNamespace(
        json=lambda: {
            "code": 0,
            "data": {"areas": [{"area_id": 0, "shape": 0, "lat": 0, "lng": 0}]},
        }
    )
    connection = Mock(side_effect=AssertionError("导出预设区域时无需连接数据库"))
    monkeypatch.setattr(crawler, "_get_db_connection", connection)
    monkeypatch.setattr(crawler, "_make_request", Mock(return_value=response))

    result = crawler.crawl_region("中国")

    assert [feature["properties"]["area_id"] for feature in result["features"]] == [0]
    assert result["metadata"]["total_features_before_dedup"] > 1
    assert result["metadata"]["success_grids"] == result["metadata"]["total_grids"]
    saved, = tmp_path.glob("dji_region_*.geojson")
    assert json.loads(saved.read_text(encoding="utf-8")) == result
    connection.assert_not_called()


# 验证区域导出选项都写入 GeoJSON 文件，命中预设时直接使用预设边界。
@pytest.mark.parametrize(
    ("options", "pattern"),
    [
        (["--output-geojson", "regions/中国"], "regions/中国.geojson"),
        (["--output-geojson"], "dji_region_*.geojson"),
        (["--no-save-dji-to-db"], "dji_region_*.geojson"),
    ],
)
def test_region_cli_exports_file(monkeypatch, tmp_path, options, pattern):
    connection = Mock(side_effect=AssertionError("导出预设区域时无需连接数据库"))
    response = SimpleNamespace(
        json=lambda: {
            "code": 0,
            "data": {"areas": [{"area_id": 7, "shape": 0, "lat": 34.72, "lng": 113.62}]},
        }
    )
    monkeypatch.setattr(cli, "setup_logging", lambda: logging.getLogger("datadajiang.test"))
    monkeypatch.setattr(cli, "DJI_CONFIG", {**DJI_CONFIG, "output_dir": tmp_path})
    monkeypatch.setattr(DJIFlySafeCrawler, "_get_db_connection", connection)
    monkeypatch.setattr(DJIFlySafeCrawler, "_make_request", Mock(return_value=response))

    assert cli.main(["--region", "中国", *options]) == 0
    saved, = tmp_path.glob(pattern)
    result = json.loads(saved.read_text(encoding="utf-8"))
    assert result["features"][0]["properties"]["area_id"] == 7
    assert result["metadata"]["total_features_after_dedup"] == 1
    connection.assert_not_called()


# 验证默认的区域采集将结果交给入库流程。
def test_region_cli_saves_to_database_by_default(monkeypatch, tmp_path):
    region = DJI_CONFIG["region_config"]["china"]
    query = Mock(return_value={"features": [{"properties": {"area_id": 7}}]})
    save = Mock(return_value=1)
    monkeypatch.setattr(cli, "setup_logging", lambda: logging.getLogger("datadajiang.test"))
    monkeypatch.setattr(cli, "DJI_CONFIG", {**DJI_CONFIG, "output_dir": tmp_path})
    monkeypatch.setattr(DJIFlySafeCrawler, "_get_region_bounds_from_db", Mock(return_value=region))
    monkeypatch.setattr(DJIFlySafeCrawler, "crawl", query)
    monkeypatch.setattr(DJIFlySafeCrawler, "_save_flyzones_to_db", save)

    assert cli.main(["--region", "中国"]) == 0
    save.assert_called_once_with([{"properties": {"area_id": 7}}], region)
    assert not list(tmp_path.iterdir())


# 验证导出写入失败时保留上一次的完整文件。
def test_geojson_serialization_error_keeps_existing_output(tmp_path):
    crawler = DJIFlySafeCrawler({**DJI_CONFIG, "output_dir": tmp_path})
    saved = tmp_path / "previous.geojson"
    saved.write_text('{"type":"FeatureCollection","features":[]}', encoding="utf-8")

    with pytest.raises(ValueError):
        crawler._save_json({"invalid": float("nan")}, saved)

    assert json.loads(saved.read_text(encoding="utf-8"))["features"] == []
    assert list(tmp_path.iterdir()) == [saved]


# 验证任一网格查询失败时，批次退出并跳过目标表写入。
def test_failed_grid_prevents_saving_valid_features_from_other_grids(monkeypatch):
    crawler = DJIFlySafeCrawler(deepcopy(DJI_CONFIG))
    region = {"name": "测试区域", "lat_min": 30, "lat_max": 31, "lng_min": 110, "lng_max": 112}
    monkeypatch.setattr(crawler, "_get_region", Mock(return_value=region))
    failure = SimpleNamespace(json=lambda: {"code": 100, "message": "测试接口错误"})
    success = SimpleNamespace(
        json=lambda: {
            "code": 0,
            "data": {"areas": [{"area_id": 1, "shape": 0, "lat": 34.72, "lng": 113.62}]},
        }
    )
    monkeypatch.setattr(crawler, "_make_request", Mock(side_effect=[success, failure]))
    save = Mock()
    monkeypatch.setattr(crawler, "_save_flyzones_to_db", save)

    with pytest.raises(RuntimeError, match="1 个网格失败"):
        crawler.crawl_region("测试区域", grid_size_km=150)

    save.assert_not_called()
