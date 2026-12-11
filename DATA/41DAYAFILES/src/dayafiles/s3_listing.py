"""S3-compatible recursive listing for a public MinIO URL.

S3 does not have real directories. A folder is represented by an object key
prefix, and this module materializes those prefixes while it reads objects.
"""

from __future__ import annotations

import json
import ssl
from dataclasses import asdict, dataclass
from typing import Iterable
from urllib.error import HTTPError, URLError
from urllib.parse import quote, unquote, urlencode, urlsplit
from urllib.request import Request, urlopen
from xml.etree import ElementTree


class ListObjectsError(RuntimeError):
    """Raised when the S3 list operation cannot be completed."""


@dataclass(frozen=True)
class FolderUrl:
    """The endpoint and object prefix extracted from a folder URL."""

    endpoint: str
    bucket: str
    prefix: str

    @property
    def list_url(self) -> str:
        """Return the base URL used for ListObjectsV2 requests."""

        return f"{self.endpoint.rstrip('/')}/{quote(self.bucket, safe='')}"

    def object_url(self, key: str) -> str:
        """Return a browser URL for an object key or virtual folder key."""

        encoded_key = quote(key, safe="/~")
        return f"{self.list_url}/{encoded_key}" if encoded_key else f"{self.list_url}/"


@dataclass(frozen=True)
class ObjectEntry:
    """A listed file or folder."""

    kind: str
    key: str
    url: str
    size: int | None = None
    etag: str | None = None
    last_modified: str | None = None
    virtual: bool = False

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-serializable representation."""

        return asdict(self)


def parse_folder_url(url: str, bucket: str | None = None) -> FolderUrl:
    """Parse a path-style MinIO/S3 folder URL.

    When ``bucket`` is supplied, every path segment before that bucket is
    treated as a reverse-proxy path. This supports the supplied URL, where
    ``minio-src`` is the proxy path and ``zm-zq-test`` is the bucket. Without
    ``bucket``, the first segment is treated as the bucket, which is the usual
    direct path-style S3 URL form.
    """

    parsed = urlsplit(url)
    if bucket is not None:
        bucket = unquote(bucket)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("folder URL must include an http or https scheme")

    segments = [unquote(segment) for segment in parsed.path.split("/") if segment]
    if not segments:
        raise ValueError("folder URL must contain a bucket path")

    if bucket is None:
        # The supplied deployment exposes MinIO below /minio-src/<bucket>/...
        # Keep the usual direct /<bucket>/... interpretation for other hosts.
        bucket_index = 1 if segments[0] == "minio-src" and len(segments) > 1 else 0
        bucket = segments[bucket_index]
    else:
        try:
            bucket_index = segments.index(bucket)
        except ValueError as exc:
            raise ValueError(
                f"bucket {bucket!r} is not present in the URL path"
            ) from exc

    prefix = "/".join(segments[bucket_index + 1 :])
    if prefix:
        prefix += "/"

    proxy_path = "/".join(segments[:bucket_index])
    endpoint = f"{parsed.scheme}://{parsed.netloc}"
    if proxy_path:
        endpoint += f"/{quote(proxy_path, safe='/')}"

    return FolderUrl(endpoint=endpoint, bucket=bucket, prefix=prefix)


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _child_text(element: ElementTree.Element, name: str) -> str | None:
    for child in element:
        if _local_name(child.tag) == name:
            return child.text or ""
    return None


def _parse_xml_page(body: bytes) -> tuple[list[dict[str, object]], bool, str | None]:
    try:
        root = ElementTree.fromstring(body)
    except ElementTree.ParseError as exc:
        raise ListObjectsError("S3 returned an invalid XML listing") from exc

    error_code = _child_text(root, "Code")
    if error_code:
        message = _child_text(root, "Message") or error_code
        raise ListObjectsError(f"S3 list failed: {error_code}: {message}")

    objects: list[dict[str, object]] = []
    for item in root.iter():
        if _local_name(item.tag) != "Contents":
            continue
        values = {_local_name(child.tag): child.text or "" for child in item}
        size_text = values.get("Size", "")
        try:
            size = int(size_text)
        except (TypeError, ValueError):
            size = None
        objects.append(
            {
                "key": values.get("Key", ""),
                "size": size,
                "etag": values.get("ETag") or None,
                "last_modified": values.get("LastModified") or None,
            }
        )

    is_truncated = (_child_text(root, "IsTruncated") or "").lower() == "true"
    token = _child_text(root, "NextContinuationToken")
    return objects, is_truncated, token or None


def _request_page(
    folder: FolderUrl,
    prefix: str,
    continuation_token: str | None,
    timeout: float,
    ssl_context: ssl.SSLContext | None,
) -> tuple[list[dict[str, object]], bool, str | None]:
    params: list[tuple[str, str]] = [("list-type", "2"), ("prefix", prefix)]
    if continuation_token:
        params.append(("continuation-token", continuation_token))
    request_url = f"{folder.list_url}?{urlencode(params)}"
    request = Request(request_url, headers={"Accept": "application/xml"})

    try:
        with urlopen(request, timeout=timeout, context=ssl_context) as response:
            body = response.read()
    except HTTPError as exc:
        body = exc.read()
        try:
            _parse_xml_page(body)
        except ListObjectsError as listing_error:
            raise ListObjectsError(
                f"S3 list failed with HTTP {exc.code}: {listing_error}"
            ) from exc
        raise ListObjectsError(f"S3 list failed with HTTP {exc.code}") from exc
    except URLError as exc:
        raise ListObjectsError(
            f"could not connect to S3 endpoint: {exc.reason}"
        ) from exc

    return _parse_xml_page(body)


def _folder_key(prefix: str, parts: Iterable[str]) -> str:
    suffix = "/".join(part for part in parts if part)
    return f"{prefix}{suffix}/" if suffix else prefix


def _entries_for_objects(
    folder: FolderUrl,
    objects: Iterable[dict[str, object]],
    include_root: bool,
) -> list[ObjectEntry]:
    entries: dict[tuple[str, str], ObjectEntry] = {}
    if include_root:
        entries[("folder", folder.prefix)] = ObjectEntry(
            kind="folder",
            key=folder.prefix,
            url=folder.object_url(folder.prefix),
            virtual=True,
        )

    for item in objects:
        key = str(item.get("key") or "")
        if not key.startswith(folder.prefix):
            continue
        relative = key[len(folder.prefix) :]
        if not relative:
            continue

        parts = [part for part in relative.split("/") if part]
        if not parts:
            continue

        parent_parts = parts if relative.endswith("/") else parts[:-1]
        for index in range(1, len(parent_parts) + 1):
            folder_key = _folder_key(folder.prefix, parent_parts[:index])
            entries.setdefault(
                ("folder", folder_key),
                ObjectEntry(
                    kind="folder",
                    key=folder_key,
                    url=folder.object_url(folder_key),
                    virtual=True,
                ),
            )

        if relative.endswith("/"):
            folder_key = _folder_key(folder.prefix, parts)
            entries[("folder", folder_key)] = ObjectEntry(
                kind="folder",
                key=folder_key,
                url=folder.object_url(folder_key),
                size=item.get("size"),
                etag=item.get("etag"),
                last_modified=item.get("last_modified"),
                virtual=False,
            )
        else:
            entries[("file", key)] = ObjectEntry(
                kind="file",
                key=key,
                url=folder.object_url(key),
                size=item.get("size"),
                etag=item.get("etag"),
                last_modified=item.get("last_modified"),
                virtual=False,
            )

    return sorted(entries.values(), key=lambda entry: (entry.key, entry.kind != "folder"))


def list_folder(
    folder: FolderUrl,
    *,
    timeout: float = 30,
    verify_tls: bool = True,
    include_root: bool = True,
) -> list[ObjectEntry]:
    """List every object below ``folder`` and materialize its parent folders."""

    ssl_context = None
    if not verify_tls:
        ssl_context = ssl._create_unverified_context()

    objects: list[dict[str, object]] = []
    token: str | None = None
    while True:
        page, is_truncated, next_token = _request_page(
            folder, folder.prefix, token, timeout, ssl_context
        )
        objects.extend(page)
        if not is_truncated:
            break
        if not next_token:
            raise ListObjectsError(
                "S3 marked the listing as truncated without a continuation token"
            )
        token = next_token

    return _entries_for_objects(folder, objects, include_root)


def get_all_files(
    url: str,
    *,
    bucket: str | None = None,
    timeout: float = 30,
    verify_tls: bool = True,
    include_root: bool = True,
) -> list[ObjectEntry]:
    """Parse ``url`` and recursively return all files and folders below it."""

    folder = parse_folder_url(url, bucket=bucket)
    return list_folder(
        folder,
        timeout=timeout,
        verify_tls=verify_tls,
        include_root=include_root,
    )


def entries_to_json(entries: Iterable[ObjectEntry]) -> str:
    """Serialize entries as UTF-8-friendly JSON."""

    return json.dumps(
        [entry.as_dict() for entry in entries],
        ensure_ascii=False,
        indent=2,
    )
