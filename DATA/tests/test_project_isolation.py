import importlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
PROJECTS = (
    ('DATADAJIANG', 'DAJIANG', 'DJI_CONFIG', 'DJIFlySafeCrawler'),
    ('DATAGAODE', 'GAODE', 'AMAP_CONFIG', 'AmapPOICrawler'),
    ('DATATIANDI', 'TIANDI', 'TIANDITU_CONFIG', 'TiandituPOICrawler'),
)


class StandaloneProjectTests(unittest.TestCase):
    def test_each_project_runs_after_being_copied_alone(self):
        env = os.environ.copy()
        env.pop('PYTHONPATH', None)
        for project, _, _, _ in PROJECTS:
            with self.subTest(project=project), tempfile.TemporaryDirectory() as tmp:
                destination = Path(tmp) / project
                shutil.copytree(
                    ROOT / project, destination,
                    ignore=shutil.ignore_patterns('settings.local.json', '.venv', '__pycache__', 'logs', 'output'),
                )
                for command in ([str(destination / 'main.py'), '--help'], ['-m', project + '.main', '--help']):
                    result = subprocess.run(
                        [sys.executable, '-B', '-X', 'utf8', *command],
                        cwd=tmp, env=env, capture_output=True, text=True, encoding='utf-8', timeout=20,
                    )
                    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                # --help must not open a database or create a log file.
                self.assertFalse((destination / 'logs').exists())

    def test_environment_and_module_imports_are_isolated(self):
        for project, prefix, config_name, _ in PROJECTS:
            with self.subTest(project=project):
                env = os.environ.copy()
                env['DB_HOST'] = 'unrelated-host'
                for _, other_prefix, _, _ in PROJECTS:
                    env[other_prefix + '_DB_HOST'] = other_prefix.lower() + '-host'
                    env[other_prefix + '_DB_PORT'] = '5433'
                    env[other_prefix + '_DB_NAME'] = other_prefix.lower() + '-db'
                    env[other_prefix + '_DB_USER'] = other_prefix.lower() + '-user'
                    env[other_prefix + '_DB_PASSWORD'] = 'test-password'
                    env[other_prefix + '_API_KEY'] = other_prefix.lower() + '-key'
                code = (
                    'import importlib, json, sys; '
                    f'cli=importlib.import_module({project + ".cli"!r}); '
                    f'cfg=importlib.import_module({project + ".config"!r}); '
                    f'print(json.dumps({{"db":cfg.DATABASE_CONFIG, "key":cfg.{config_name}.get("api_key"), '
                    '"modules":list(sys.modules), "output":str(cfg.OUTPUT_DIR), "logs":str(cfg.LOG_DIR)}))'
                )
                result = subprocess.run(
                    [sys.executable, '-B', '-X', 'utf8', '-c', code], cwd=ROOT, env=env,
                    capture_output=True, text=True, encoding='utf-8', timeout=20,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                data = json.loads(result.stdout)
                self.assertEqual(data['db'], {
                    'host': prefix.lower() + '-host', 'port': 5433,
                    'database': prefix.lower() + '-db', 'user': prefix.lower() + '-user',
                    'password': 'test-password',
                })
                if project != 'DATADAJIANG':
                    self.assertEqual(data['key'], prefix.lower() + '-key')
                self.assertEqual(Path(data['output']), ROOT / project / 'output')
                self.assertEqual(Path(data['logs']), ROOT / project / 'logs')
                for other, _, _, _ in PROJECTS:
                    if other != project:
                        self.assertFalse(any(n == other or n.startswith(other + '.') for n in data['modules']))
                self.assertNotIn('config', data['modules'])
                self.assertNotIn('src.crawlers', data['modules'])

    def test_each_crawler_connects_using_its_own_settings(self):
        bases = set()
        for project, prefix, config_name, class_name in PROJECTS:
            with self.subTest(project=project):
                config_module = importlib.import_module('DATA.' + project + '.config')
                cls = getattr(importlib.import_module('DATA.' + project + '.src.crawler'), class_name)
                bases.add(cls.__bases__[0])
                database = {'host': prefix + '-host', 'port': 5432, 'database': prefix + '-db',
                            'user': 'test-user', 'password': 'test-password'}
                crawler = cls({**getattr(config_module, config_name), 'db_config': database})
                with patch('psycopg2.connect') as connect:
                    crawler._get_db_connection()
                connect.assert_called_once_with(
                    host=database['host'], port=5432, dbname=database['database'],
                    user='test-user', password='test-password',
                )
        self.assertEqual(len(bases), 3)


class ProjectCommandTests(unittest.TestCase):
    def setUp(self):
        self.stack_stdout = redirect_stdout(io.StringIO())
        self.stack_stderr = redirect_stderr(io.StringIO())
        self.stack_stdout.__enter__()
        self.stack_stderr.__enter__()
        self.addCleanup(self.stack_stdout.__exit__, None, None, None)
        self.addCleanup(self.stack_stderr.__exit__, None, None, None)

    def test_gaode_command_routes_district_with_its_own_config(self):
        cli = importlib.import_module('DATA.DATAGAODE.cli')
        with patch.object(cli, 'setup_logging'), patch.object(cli, 'AmapPOICrawler') as crawler:
            status = cli.main(['--region', '东昌府区', '--grid-size', '50000', '--keywords', '学校'])
        self.assertEqual(status, 0)
        self.assertEqual(crawler.call_args.args[0]['db_config'], cli.AMAP_CONFIG['db_config'])
        self.assertIsNot(crawler.call_args.args[0]['db_config'], cli.AMAP_CONFIG['db_config'])
        crawler.return_value.crawl_region.assert_called_once_with(
            region_name='东昌府区', grid_size_m=50000, keywords='学校',
        )

    def test_tiandi_all_mode_uses_local_type_names(self):
        cli = importlib.import_module('DATA.DATATIANDI.cli')
        types = {'status': '1', 'types': [
            {'name': '学校', 'subtypes': [{'name': '小学'}, {'name': '学校'}]},
            {'name': '医院'},
        ]}
        with (
            patch.object(cli, 'setup_logging'),
            patch.object(cli, 'get_poi_types', return_value=types) as get_types,
            patch.object(cli, 'TiandituPOICrawler') as crawler,
        ):
            status = cli.main(['--region', '郑州市', '--keywords', 'all'])
        self.assertEqual(status, 0)
        get_types.assert_called_once_with(cli.TIANDITU_CONFIG['db_config'])
        crawler.return_value.crawl_region.assert_called_once_with(
            region_name='郑州市', grid_size_m=None, keywords=['学校', '小学', '医院'],
        )

    def test_dajiang_database_failure_stops_before_api_requests(self):
        cli = importlib.import_module('DATA.DATADAJIANG.cli')
        with patch.object(cli, 'setup_logging'), patch.object(cli, 'DJIFlySafeCrawler') as crawler:
            crawler.return_value.ensure_db_connection.side_effect = RuntimeError('database unavailable')
            status = cli.main(['--region', '河南省', '--grid-size', '200'])
        self.assertEqual(status, 1)
        crawler.return_value.crawl_region.assert_not_called()
        crawler.return_value.crawl.assert_not_called()

    def test_invalid_bounds_fail_before_constructing_crawler(self):
        for project, _, _, cls_name in PROJECTS[1:]:
            with self.subTest(project=project):
                cli = importlib.import_module('DATA.' + project + '.cli')
                with patch.object(cli, 'setup_logging') as setup, patch.object(cli, cls_name) as crawler:
                    with self.assertRaises(SystemExit) as error:
                        cli.main(['--lat-min', '34.65'])
                self.assertEqual(error.exception.code, 2)
                setup.assert_not_called()
                crawler.assert_not_called()

    def test_type_database_reads_use_project_connection(self):
        for project, prefix, _, _ in PROJECTS[1:]:
            with self.subTest(project=project):
                module = importlib.import_module('DATA.' + project + '.poi_types')
                conn = MagicMock()
                cursor = conn.cursor.return_value.__enter__.return_value
                cursor.fetchall.side_effect = [[('001', '学校')], [('001001', '小学')]]
                database = {'host': prefix + '-host'}
                with patch('psycopg2.connect', return_value=conn) as connect:
                    result = module.get_poi_types(database)
                connect.assert_called_once_with(**database)
                self.assertEqual(result['types'], [
                    {'code': '001', 'name': '学校', 'subtypes': [{'code': '001001', 'name': '小学'}]},
                ])
                conn.close.assert_called_once()

    def test_old_entry_dispatches_only_selected_project(self):
        import main as legacy

        cases = [
            (['--category', 'dji', '--action', 'dji', '--region', '河南省'],
             'DATA.DATADAJIANG.cli', ['--region', '河南省']),
            (['--category', 'poi', '--provider', 'amap', '--action', 'poidata', '--region', '东昌府区'],
             'DATA.DATAGAODE.cli', ['--action', 'poidata', '--region', '东昌府区']),
            (['--category', 'poi', '--provider', 'tianditu', '--action', 'poitype'],
             'DATA.DATATIANDI.cli', ['--action', 'poitype']),
        ]
        for args, project, remaining in cases:
            with self.subTest(project=project), patch.object(legacy.importlib, 'import_module') as load:
                load.return_value.main.return_value = 0
                self.assertEqual(legacy.main(args), 0)
                load.assert_called_once_with(project)
                load.return_value.main.assert_called_once_with(remaining)


if __name__ == '__main__':
    unittest.main()
