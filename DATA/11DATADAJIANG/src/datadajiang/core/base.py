"""提供采集器共用的 HTTP 请求、JSON 文件输出和 PostgreSQL 连接方法。"""
import json
from pathlib import Path
from tempfile import NamedTemporaryFile

import requests
try:
    import psycopg2
except ImportError:
    psycopg2 = None

class BaseCrawler:
    """持有采集配置，为子类提供网络请求、结果输出和数据库连接能力。"""

    # 初始化爬虫基类
    #
    # Args:
    #     config (dict): 爬虫配置字典，应包含以下关键字:
    #         - timeout: 请求超时时间（可选，默认30秒）
    #         - output_dir: 输出目录（可选，默认'output'）
    def __init__(self, config):
        # 保存配置
        self.config = config

        # 设置超时时间，默认为30秒
        self.timeout = config.get("timeout", 30)

        # 设置输出目录，默认为'output'
        self.output_dir = config.get("output_dir", "output")

        # 调用方通过采集配置启用入库。
        self.save_to_db = config.get("save_to_db", False)
        self.db_table = config.get("db_table")
        self.db_config = config.get("db_config", {})

    # 发送HTTP请求（私有方法）
    #
    # 封装requests库，提供统一的请求接口和错误处理。
    #
    # Args:
    #     url (str): 请求URL
    #     method (str): 请求方法，支持'GET'和'POST'（默认'GET'）
    #     params (dict): URL参数（查询字符串）
    #     headers (dict): 请求头
    #     data (dict): 请求体数据（POST时使用）
    #
    # Returns:
    #     requests.Response: 响应对象
    #
    # Raises:
    #     ValueError: 不支持的请求方法
    #     Exception: 请求失败时抛出异常
    def _make_request(self, url, method="GET", params=None, headers=None, data=None):
        try:
            # 根据请求方法选择对应的requests方法
            if method.upper() == "GET":
                resp = requests.get(
                    url,
                    params=params,
                    headers=headers,
                    timeout=self.timeout,
                )
            elif method.upper() == "POST":
                resp = requests.post(
                    url,
                    params=params,
                    headers=headers,
                    data=data,
                    timeout=self.timeout,
                )
            else:
                raise ValueError(f"不支持的请求方法: {method}")

            # HTTP 4xx 和 5xx 统一交给下方分支提取响应详情。
            resp.raise_for_status()

            return resp

        except requests.exceptions.HTTPError as e:
            # 优先保留接口错误码和提示。无法提取时只记录响应正文开头，限制日志长度。
            detail = ""
            if e.response is not None:
                try:
                    text = e.response.text
                    detail = text[:300]
                    if "application/json" in e.response.headers.get(
                        "Content-Type", ""
                    ) or text.strip().startswith("{"):
                        try:
                            body = e.response.json()
                            if isinstance(body, dict):
                                code = (
                                    body.get("code")
                                    or body.get("infocode")
                                    or body.get("status")
                                )
                                msg = (
                                    body.get("msg")
                                    or body.get("message")
                                    or body.get("cndesc")
                                )
                                resolve = body.get("resolve")
                                json_detail = []
                                if code is not None:
                                    json_detail.append(f"code={code}")
                                if msg:
                                    json_detail.append(f"msg={msg}")
                                if resolve:
                                    json_detail.append(f"resolve={resolve}")
                                if json_detail:
                                    detail = " | ".join(json_detail)
                        except ValueError:
                            pass
                except Exception:
                    pass
            if detail:
                raise RuntimeError(f"请求失败：{e} | 响应：{detail}") from e
            raise RuntimeError(f"请求失败：{e}") from e
        except requests.exceptions.RequestException as e:
            raise RuntimeError(f"请求失败：{e}") from e

    # 将 JSON 写入目标路径。相对路径以 output_dir 为基准，返回保存后的绝对路径。
    def _save_json(self, data, filename):
        filepath = (Path(self.output_dir) / filename).absolute()
        filepath.parent.mkdir(parents=True, exist_ok=True)

        # 在同一个目录中完成写入，再替换目标文件，读取方可以获得完整结果。
        stream = NamedTemporaryFile(mode="w", encoding="utf-8", dir=filepath.parent, delete=False)
        temporary = Path(stream.name)
        try:
            with stream:
                json.dump(data, stream, ensure_ascii=False, indent=2, allow_nan=False)
            temporary.replace(filepath)
        finally:
            temporary.unlink(missing_ok=True)
        return str(filepath)

    # 创建PostgreSQL连接。
    def _get_db_connection(self):
        if psycopg2 is None:
            raise RuntimeError(
                "缺少psycopg2-binary依赖，请先执行 python -m pip install -e ."
            )
        return psycopg2.connect(
            host=self.db_config.get("host"),
            port=self.db_config.get("port"),
            dbname=self.db_config.get("database"),
            user=self.db_config.get("user"),
            password=self.db_config.get("password"),
        )

    # 在执行爬取前验证数据库可用；失败时阻止后续任务。
    def ensure_db_connection(self):
        conn = None
        try:
            conn = self._get_db_connection()
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
        except Exception as exc:
            raise RuntimeError(f"数据库连接失败，已终止任务: {exc}") from exc
        finally:
            if conn is not None:
                conn.close()

    # 爬取数据（抽象方法，子类必须实现）
    #
    # 子类应重写此方法实现具体的爬取逻辑。
    #
    # Args:
    #     **kwargs: 爬取参数（如坐标、半径等）
    #
    # Returns:
    #     爬取结果（具体类型由子类定义）
    #
    # Raises:
    #     NotImplementedError: 如果子类未实现此方法
    def crawl(self, **kwargs):
        raise NotImplementedError("子类必须实现crawl方法")
