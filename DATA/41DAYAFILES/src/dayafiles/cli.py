"""Command-line interface for the recursive MinIO/S3 listing."""

from __future__ import annotations

import argparse
import sys

from .s3_listing import (
    ListObjectsError,
    entries_to_json,
    list_folder,
    parse_folder_url,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Recursively list files and folders below a public MinIO/S3 URL."
    )
    parser.add_argument(
        "url", help="Folder URL, including its trailing slash when possible"
    )
    parser.add_argument(
        "--bucket",
        help="Bucket name when the URL contains a reverse-proxy path, such as minio-src",
    )
    parser.add_argument(
        "--format",
        choices=("json", "table", "urls"),
        default="json",
        help="Output format, default: json",
    )
    parser.add_argument(
        "--output", help="Write output to a UTF-8 file instead of stdout"
    )
    parser.add_argument(
        "--timeout", type=float, default=30, help="HTTP timeout in seconds"
    )
    parser.add_argument(
        "--insecure",
        action="store_true",
        help="Skip TLS certificate verification for a test server",
    )
    parser.add_argument(
        "--no-root",
        action="store_true",
        help="Do not include the requested root folder in the result",
    )
    return parser.parse_args()


def _render_table(entries) -> str:
    lines = ["kind\tkey\tsize\turl"]
    for entry in entries:
        size = "" if entry.size is None else str(entry.size)
        lines.append(f"{entry.kind}\t{entry.key}\t{size}\t{entry.url}")
    return "\n".join(lines)


def main() -> int:
    args = parse_args()
    try:
        folder = parse_folder_url(args.url, bucket=args.bucket)
        entries = list_folder(
            folder,
            timeout=args.timeout,
            verify_tls=not args.insecure,
            include_root=not args.no_root,
        )
    except (ValueError, ListObjectsError) as exc:
        print(f"错误: {exc}", file=sys.stderr)
        return 1

    if args.format == "json":
        output = entries_to_json(entries)
    elif args.format == "urls":
        output = "\n".join(entry.url for entry in entries)
    else:
        output = _render_table(entries)

    if args.output:
        with open(args.output, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(output)
            stream.write("\n")
    else:
        print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
