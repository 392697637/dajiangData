"""旧版统一命令的兼容入口；实现位于三个独立项目。"""
import argparse
import importlib


def main(argv=None):
    parser = argparse.ArgumentParser(
        description='兼容入口：大疆 / 高德 / 天地图',
        epilog='独立入口：DATA/DATADAJIANG/main.py、DATA/DATAGAODE/main.py、DATA/DATATIANDI/main.py；各入口 --help 查看参数。',
    )
    parser.add_argument('--category', required=True, choices=['poi', 'dji'])
    parser.add_argument('--provider', choices=['amap', 'tianditu'])
    parser.add_argument('--action', choices=['poitype', 'poidata', 'dji'])
    args, remaining = parser.parse_known_args(argv)
    if args.category == 'dji':
        if args.provider or args.action not in (None, 'dji'):
            parser.error('大疆仅支持 --action dji，无需 --provider')
        module_name = 'DATA.DATADAJIANG.cli'
    else:
        if not args.provider or args.action not in ('poitype', 'poidata'):
            parser.error('POI必须指定 --provider 和 --action poitype/poidata')
        module_name = {'amap': 'DATA.DATAGAODE.cli', 'tianditu': 'DATA.DATATIANDI.cli'}[args.provider]
        remaining = ['--action', args.action, *remaining]
    return importlib.import_module(module_name).main(remaining)


if __name__ == '__main__':
    raise SystemExit(main())
