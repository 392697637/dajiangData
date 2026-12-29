# 41DAYAFILES

**整理日期** 2026-12-29

这个小工具通过 MinIO/S3 的 `ListObjectsV2` 接口递归获取一个对象前缀下的文件，并根据对象 key 生成文件夹条目。

S3/MinIO 没有真正的文件夹。`a/b/c.jpg` 只是一条对象 key，`a/` 和 `a/b/` 是从 key 推导出的虚拟文件夹。只有以 `/` 结尾的目录标记对象才是存储服务中实际存在的空文件夹。

安装需要 Python 3.10 或更高版本。包定义中的 dayafiles 命令对应 dayafiles.cli:main。[pyproject.toml](pyproject.toml)

## 安装

```powershell
cd DATA/41DAYAFILES
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e .
```

## 使用示例

示例 URL 中 `minio-src` 是反向代理路径，`zm-zq-test` 是 bucket。显式传入 bucket 可以准确解析这类 URL。

```powershell
dayafiles "https://lxtest.zhuoyilingxi.com:8088/minio-src/zm-zq-test/ktdTest/8UUXN9P00A0PC8/20260713/467645532032213248/" `
  --bucket zm-zq-test `
  --format json `
  --output files.json
```

输出中 `kind` 为 `file` 的条目是文件，`kind` 为 `folder` 的条目是文件夹。`url` 是对应文件或对象前缀的访问地址。

当前链接的清单快照位于 [output/files.json](output/files.json)，包含 328 个文件和 2 个文件夹，总文件大小约 1.34 GB。对象会变化时重新执行上面的命令即可更新快照。

也可以输出表格或只输出 URL。

```powershell
dayafiles "https://lxtest.zhuoyilingxi.com:8088/minio-src/zm-zq-test/ktdTest/8UUXN9P00A0PC8/20260713/467645532032213248/" --bucket zm-zq-test --format table
dayafiles "https://lxtest.zhuoyilingxi.com:8088/minio-src/zm-zq-test/ktdTest/8UUXN9P00A0PC8/20260713/467645532032213248/" --bucket zm-zq-test --format urls
```

在 Python 中也可以直接调用。

```python
from dayafiles import get_all_files

entries = get_all_files(
    "https://lxtest.zhuoyilingxi.com:8088/minio-src/zm-zq-test/ktdTest/8UUXN9P00A0PC8/20260713/467645532032213248/",
    bucket="zm-zq-test",
)
for entry in entries:
    print(entry.kind, entry.url)
```

如果测试环境的 HTTPS 证书不受本机信任，可以临时加 `--insecure`。生产环境应修复证书后再连接。

## 权限要求

能够访问已知的 JPEG 地址，只能说明对象读取权限可用。递归列目录还需要 MinIO 对 bucket 授予 `s3:ListBucket` 权限。若返回 `AccessDenied`，需要让后端提供一个列目录接口，或者由后端生成对象清单，单靠文件 URL 无法推导同级的其他对象。
