"""下载地理数据，并在完整校验后发布缓存。"""

from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urlsplit

from requests import RequestException


# 缓存按数据源独立保存，下载或校验失败时保留旧文件。
def download_file(session, url, cache, timeout, validate, refresh=False, *, resolve_url=None):
    if cache.is_file() and not refresh:
        try:
            validate(cache)
            return cache
        except (OSError, ValueError):
            pass

    cache.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        if resolve_url is not None:
            url = resolve_url(url)
        with session.get(url, stream=True, timeout=timeout) as response:
            response.raise_for_status()
            with NamedTemporaryFile(dir=cache.parent, prefix=f".{cache.stem}-", suffix=".part",
                                    delete=False) as stream:
                temporary = Path(stream.name)
                for chunk in response.iter_content(chunk_size=64 * 1024):
                    stream.write(chunk)
                expected = response.headers.get("Content-Length")
                if expected and not response.headers.get("Content-Encoding") and stream.tell() != int(expected):
                    raise OSError(f"{cache.name} 下载字节数与响应声明不符")
        validate(temporary)
        temporary.replace(cache)
        return cache
    except RequestException as exc:
        if resolve_url is None:
            raise
        # 下载地址可能带临时签名，错误消息只记录主机和状态。
        status = exc.response.status_code if exc.response is not None else type(exc).__name__
        raise OSError(f"{urlsplit(url).hostname} 下载失败（{status}）") from exc
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


# 用数据源 ID 和请求 URL 隔离缓存，返回适合写入成果的来源地址。
def download_source(session, settings, source, suffix, validate, *, refresh=False, url=None, resolve_url=None):
    request_url = url or source.url
    digest = sha256(request_url.encode("utf-8")).hexdigest()[:16]
    cache = settings.cache_dir / "sources" / source.id / f"{digest}{suffix}"
    path = download_file(session, request_url, cache, settings.timeout, validate, refresh, resolve_url=resolve_url)
    parts = urlsplit(source.url)
    source_url = parts._replace(netloc=parts.netloc.rsplit("@", 1)[-1], query="", fragment="").geturl()
    return path, source_url
