"""通过项目入口检查命令行帮助。"""

import json
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from datagaode import main as cli
from datagaode.core.crawler import AmapPOICrawler

# 验证帮助显示查询方式、筛选参数和输出示例。
def test_cli_help():
    result = subprocess.run(
        [sys.executable, "-m", "datagaode.main", "--help"],
        check=True,
        capture_output=True,
    )
    assert b"usage:" in result.stdout
    for flag in (b"--action", b"--bounds", b"--radius", b"--types", b"--output-geojson"):
        assert flag in result.stdout


# 验证省略范围时在初始化采集前提示区县参数。
def test_search_requires_a_scope(monkeypatch, capsys):
    setup = Mock()
    monkeypatch.setattr(cli, "setup_logging", setup)

    with pytest.raises(SystemExit) as error:
        cli.main([])
    assert error.value.code == 2
    assert "请用 --region 指定区县名称或编码" in capsys.readouterr().err
    setup.assert_not_called()


# 验证显式全国采集默认入库，分类编码用于每个网格请求。
def test_explicit_nationwide_defaults_to_database(monkeypatch):
    config = {**cli.AMAP_CONFIG, "api_key": "test-key", "request_delay": 0, "polygon_page_size": 25}
    monkeypatch.setattr(cli, "AMAP_CONFIG", config)
    monkeypatch.setattr(cli, "setup_logging", Mock())
    response = SimpleNamespace(json=lambda: {"status": "1", "pois": [{"id": "poi-1"}]})
    request = Mock(return_value=response)
    save = Mock(return_value=1)
    monkeypatch.setattr(AmapPOICrawler, "_make_request", request)
    monkeypatch.setattr(AmapPOICrawler, "_save_pois_to_db", save)

    assert cli.main(["--region", "中国", "--types", "141200,090000"]) == 0
    assert request.call_count == 3416
    assert all(call.kwargs["params"]["types"] == "141200|090000" for call in request.call_args_list)
    assert save.call_args.kwargs["table_name"] == "gis_poi_gd_china"
    assert save.call_args.args[0] == [{"id": "poi-1"}]


# 验证每页 count 相同时继续翻页，并将两个点导出到指定路径。
def test_bounds_geojson_reads_multiple_pages(monkeypatch, tmp_path):
    config = {
        **cli.AMAP_CONFIG, "api_key": "test-key", "request_delay": 0,
        "polygon_page_size": 1, "output_dir": str(tmp_path),
    }
    monkeypatch.setattr(cli, "AMAP_CONFIG", config)
    monkeypatch.setattr(cli, "setup_logging", Mock())
    responses = iter([
        {"status": "1", "count": "1", "pois": [{"id": "a", "location": "113.60,34.70"}]},
        {"status": "1", "count": "1", "pois": [{"id": "b", "location": "113.61,34.71"}]},
        {"status": "1", "count": "0", "pois": []},
    ])
    request = Mock(side_effect=lambda *args, **kwargs: SimpleNamespace(json=lambda: next(responses)))
    save = Mock(side_effect=AssertionError("GeoJSON 模式不写数据库"))
    monkeypatch.setattr(AmapPOICrawler, "_make_request", request)
    monkeypatch.setattr(AmapPOICrawler, "_save_pois_to_db", save)

    assert cli.main([
        "--bounds", "113.56", "34.65", "113.75", "34.80", "--grid-size-km", "100",
        "--output-geojson", "sample/pois",
    ]) == 0
    result = json.loads((tmp_path / "sample" / "pois.geojson").read_text(encoding="utf-8"))
    assert result["type"] == "FeatureCollection"
    assert result["metadata"]["coordinate_system"] == "GCJ-02"
    assert [feature["geometry"]["coordinates"] for feature in result["features"]] == [[113.60, 34.70], [113.61, 34.71]]
    assert [call.kwargs["params"]["page_num"] for call in request.call_args_list] == [1, 2, 3]


# 验证网格查询途中遇到接口错误时跳过入库和文件输出。
def test_bounds_aborts_export_when_a_grid_fails(monkeypatch):
    config = {**cli.AMAP_CONFIG, "api_key": "test-key", "request_delay": 0}
    monkeypatch.setattr(cli, "AMAP_CONFIG", config)
    monkeypatch.setattr(cli, "setup_logging", Mock())
    request = Mock(side_effect=[
        SimpleNamespace(json=lambda: {"status": "1", "count": "1", "pois": [{"id": "a"}]}),
        SimpleNamespace(json=lambda: {"status": "0", "info": "SERVICE_NOT_AVAILABLE", "infocode": "10002"}),
    ])
    save = Mock()
    monkeypatch.setattr(AmapPOICrawler, "_make_request", request)
    monkeypatch.setattr(AmapPOICrawler, "_save_pois_to_db", save)
    monkeypatch.setattr(AmapPOICrawler, "_save_json", save)

    assert cli.main(["--bounds", "113.56", "34.65", "113.75", "34.80", "--grid-size-km", "10"]) == 1
    assert request.call_count == 2
    save.assert_not_called()
