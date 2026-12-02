"""覆盖单点查询、网格中心、区域去重和批次失败处理。"""

import logging
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from datadajiang import main as cli
from datadajiang.config import DJI_CONFIG
from datadajiang.core.crawler import DJIFlySafeCrawler
from datadajiang.core.geo import generate_grid_points


def test_point_query_accepts_empty_result_without_database(monkeypatch, capsys):
    """验证单点查询收到空列表时正常结束，且数据库连接调用次数为零。"""
    connection = Mock(side_effect=AssertionError("单点查询不连接数据库"))
    response = SimpleNamespace(json=lambda: {"code": 0, "data": {"areas": []}})
    monkeypatch.setattr(cli, "setup_logging", lambda: logging.getLogger("datadajiang.test"))
    monkeypatch.setattr(DJIFlySafeCrawler, "_get_db_connection", connection)
    monkeypatch.setattr(DJIFlySafeCrawler, "_make_request", Mock(return_value=response))

    assert cli.main(["--lat", "34.72", "--lng", "113.62", "--radius", "5000"]) == 0
    assert "0 个飞行限制区" in capsys.readouterr().out
    connection.assert_not_called()


def test_small_region_uses_the_center_of_its_only_grid():
    """验证区域只分到一个网格时，查询点位于区域中心。"""
    points = generate_grid_points(34, 35, 113, 114, 1_000_000)

    assert points == [(34.5, 113.5, 1)]


def test_read_only_region_uses_preset_and_keeps_zero_area_id(monkeypatch):
    """验证只采集时可直接使用区域预设，并保留编号为 0 的去重结果。"""
    config = {**DJI_CONFIG, "save_to_db": False}
    crawler = DJIFlySafeCrawler(config)
    response = SimpleNamespace(
        json=lambda: {
            "code": 0,
            "data": {"areas": [{"area_id": 0, "shape": 0, "lat": 0, "lng": 0}]},
        }
    )
    connection = Mock(side_effect=AssertionError("只采集预设区域时无需连接数据库"))
    monkeypatch.setattr(crawler, "_get_db_connection", connection)
    monkeypatch.setattr(crawler, "_make_request", Mock(return_value=response))

    result = crawler.crawl_region("中国")

    assert [feature["properties"]["area_id"] for feature in result["features"]] == [0]
    assert result["metadata"]["total_features_before_dedup"] > 1
    assert result["metadata"]["success_grids"] == result["metadata"]["total_grids"]
    connection.assert_not_called()


def test_failed_grid_prevents_saving_valid_features_from_other_grids(monkeypatch):
    """验证任一网格查询失败时，批次退出并跳过目标表写入。"""
    crawler = DJIFlySafeCrawler(deepcopy(DJI_CONFIG))
    monkeypatch.setattr(crawler, "_get_region", Mock(return_value=DJI_CONFIG["region_config"]["china"]))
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
        crawler.crawl_region("中国", grid_size_km=5000)

    save.assert_not_called()
