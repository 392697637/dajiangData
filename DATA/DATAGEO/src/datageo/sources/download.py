"""下载地理数据，并在完整校验后发布缓存。"""

from pathlib import Path
from tempfile import NamedTemporaryFile


# 缓存按数据源独立保存，下载或校验失败时保留旧文件。
def download_file(session, url, cache, timeout, validate, refresh=False):
    if cache.is_file() and not refresh:
        try:
            validate(cache)
            return cache
        except (OSError, ValueError):
            pass

    cache.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with session.get(url, stream=True, timeout=timeout) as response:
            response.raise_for_status()
            with NamedTemporaryFile(dir=cache.parent, prefix=f".{cache.stem}-", suffix=".part",
                                    delete=False) as stream:
                temporary = Path(stream.name)
                for chunk in response.iter_content(chunk_size=1024 * 1024):
                    stream.write(chunk)
                expected = response.headers.get("Content-Length")
                if expected and not response.headers.get("Content-Encoding") and stream.tell() != int(expected):
                    raise OSError(f"{cache.name} 下载字节数与响应声明不符")
        validate(temporary)
        temporary.replace(cache)
        return cache
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
