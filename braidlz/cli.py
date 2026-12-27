"""Command line interface for braidlz."""

from __future__ import annotations

import argparse
import json
import lzma
import os
import sys
import tempfile
import time
import zlib
from collections import Counter
from pathlib import Path

from . import __version__
from .archive import (
    collect_paths,
    create_archive,
    extract_archive,
    inspect_archive,
    list_archive,
    parse_archive,
    verify_archive,
)
from .codec import DEFAULT_BLOCK_SIZE, METHODS, compress, decompress
from .corpus import make_corpus
from .errors import BraidError


def _human_bytes(value: int) -> str:
    if value < 1024:
        return f"{value} B"
    if value < 1024 * 1024:
        return f"{value:,} B ({value / 1024:.1f} KiB)"
    return f"{value:,} B ({value / (1024 * 1024):.2f} MiB)"


def _percent(value: float) -> str:
    return f"{value * 100:.1f}%"


def _atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_name: str | None = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".braid-out-", delete=False) as handle:
            temp_name = handle.name
            handle.write(data)
        os.replace(temp_name, path)
        temp_name = None
    finally:
        if temp_name:
            try:
                os.unlink(temp_name)
            except OSError:
                pass


def _read_archive(path: str) -> bytes:
    if path == "-":
        return sys.stdin.buffer.read()
    return Path(path).read_bytes()


def _ensure_output_outside_inputs(paths: list[str], output: str) -> None:
    target = Path(output).resolve()
    for raw in paths:
        source = Path(raw).resolve()
        if source == target or (source.is_dir() and target.is_relative_to(source)):
            raise BraidError("输出文件不能放在待打包目录内（或等于输入文件）；请换一个位置")


def command_pack(args: argparse.Namespace) -> int:
    _ensure_output_outside_inputs(args.paths, args.output)
    collected = collect_paths(args.paths)
    items = dict(collected)
    payload = create_archive(items, block_size=args.block_size, effort=args.effort)
    _atomic_write(Path(args.output), payload)
    archive = parse_archive(payload)
    original = sum(entry.size for entry in archive.entries)
    methods = Counter(block.method for entry in archive.entries for block in entry.blocks)
    print(f"已打包  {args.output}")
    print(f"  文件    {len(archive.entries)} 个")
    print(f"  原始    {_human_bytes(original)}")
    print(f"  归档    {_human_bytes(len(payload))}  ·  保留 {_percent(len(payload) / original) if original else '—'}")
    print(f"  分块    {sum(methods.values())} 个  ·  " + " / ".join(f"{m} {methods[m]}" for m in METHODS if methods[m]))
    return 0


def command_unpack(args: argparse.Namespace) -> int:
    data = _read_archive(args.archive)
    names = extract_archive(data, args.dest, force=args.force)
    print(f"已解包  {len(names)} 个文件 → {args.dest}")
    for name in names:
        print(f"  {name}")
    return 0


def command_list(args: argparse.Namespace) -> int:
    data = _read_archive(args.archive)
    rows = list_archive(data)
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        return 0
    if not rows:
        print("（空归档）")
        return 0
    path_width = max(8, *(len(row["path"]) for row in rows))
    print(f"{'路径'.ljust(path_width)}  {'原始':>12}  {'存储':>12}  方法")
    print("-" * (path_width + 44))
    for row in rows:
        methods = "→".join(dict.fromkeys(row["methods"])) or "空文件"
        print(f"{row['path'].ljust(path_width)}  {row['size']:>12,}  {row['stored_size']:>12,}  {methods}")
    return 0


def command_inspect(args: argparse.Namespace) -> int:
    data = _read_archive(args.archive)
    report = inspect_archive(data)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0
    print(f"BRAID1 v{report['version']}  ·  归档 {_human_bytes(report['archive_size'])}  ·  原始 {_human_bytes(report['original_size'])}")
    print(f"归档块大小上限  {_human_bytes(report['block_size'])}")
    for entry in report["entries"]:
        print()
        print(f"{entry['path']}  ·  {_human_bytes(entry['size'])} → {entry['stored_size']:,} B  ·  CRC32 {entry['crc32']}")
        if not entry["blocks"]:
            print("  （空文件，无块）")
        for block in entry["blocks"]:
            print(
                f"  块 #{block['index']:<3} {block['method']:<5} "
                f"{block['input_size']:>8,} → {block['stored_size']:>8,} B "
                f"(负载 {block['payload_size']:,} + 块头 {block['stored_size'] - block['payload_size']})"
            )
    return 0


def command_verify(args: argparse.Namespace) -> int:
    data = _read_archive(args.archive)
    report = verify_archive(data)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"通过  {report['entries']} 个条目，{report['original_size']:,} 字节；所有块与文件 CRC32 一致。")
        print("已逐块完整解码（并非只检查归档表）。")
    return 0


def command_bench(args: argparse.Namespace) -> int:
    corpus = make_corpus()
    rows = []
    for name, data in corpus.items():
        start = time.perf_counter()
        result = compress(data, block_size=args.block_size, effort=args.effort)
        elapsed = time.perf_counter() - start
        if decompress(result.payload) != data:
            raise BraidError(f"基准样本 {name} 回环校验失败")
        zlib_size = len(zlib.compress(data, 9))
        lzma_size = len(lzma.compress(data, preset=6))
        methods = Counter(block.method for block in result.blocks)
        rows.append(
            {
                "name": name,
                "original": len(data),
                "braidlz": result.compressed_size,
                "zlib9": zlib_size,
                "lzma6": lzma_size,
                "seconds": elapsed,
                "blocks": len(result.blocks),
                "methods": dict(methods),
            }
        )
    totals = {
        "original": sum(r["original"] for r in rows),
        "braidlz": sum(r["braidlz"] for r in rows),
        "zlib9": sum(r["zlib9"] for r in rows),
        "lzma6": sum(r["lzma6"] for r in rows),
        "seconds": sum(r["seconds"] for r in rows),
    }
    if args.json:
        print(json.dumps({"effort": args.effort, "block_size": args.block_size, "rows": rows, "total": totals}, ensure_ascii=False, indent=2))
        return 0
    print(f"braidlz {__version__}  ·  effort={args.effort}  ·  block_size={args.block_size}")
    print("内置五样本，仅用于回归与展示，不代表通用语料排名。")
    print()
    print(f"{'样本':<8} {'原始':>8} {'zlib -9':>9} {'lzma -6':>9} {'braidlz':>9} {'相对zlib':>9} {'耗时':>9}  方法")
    print("-" * 82)
    for row in rows:
        vs_zlib = (1 - row["braidlz"] / row["zlib9"]) * 100
        methods = "/".join(f"{key}:{value}" for key, value in row["methods"].items())
        print(
            f"{row['name']:<8} {row['original']:>8,} {row['zlib9']:>9,} {row['lzma6']:>9,} "
            f"{row['braidlz']:>9,} {vs_zlib:>+8.1f}% {row['seconds'] * 1000:>7.1f}ms  {methods}"
        )
    print("-" * 82)
    total_vs_zlib = (1 - totals["braidlz"] / totals["zlib9"]) * 100
    print(
        f"{'合计':<8} {totals['original']:>8,} {totals['zlib9']:>9,} {totals['lzma6']:>9,} "
        f"{totals['braidlz']:>9,} {total_vs_zlib:>+8.1f}% {totals['seconds'] * 1000:>7.1f}ms"
    )
    print("“相对zlib”为正表示 braidlz 更小；这是自选教学样本，不是对 zlib/lzma 的普遍胜负声明。")
    return 0


def command_demo(args: argparse.Namespace) -> int:
    from .workbench import build_workbench

    html = build_workbench()
    path = Path(args.output).resolve()
    _atomic_write(path, html.encode("utf-8"))
    print(f"工作台已写出  {path}  ({len(html.encode('utf-8')):,} bytes)")
    print("完全离线：没有 CDN、外部字体、遥测或运行时压缩依赖。")
    if args.open:
        import webbrowser

        webbrowser.open(path.as_uri())
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="braidlz",
        description="braidlz — 把 LZ77、RLE 与规范 Huffman 织在一起的纯 Python 无损压缩器。",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    pack = sub.add_parser("pack", help="把文件或目录打包为 .braid 归档")
    pack.add_argument("paths", nargs="+", help="输入文件/目录（目录保留自身名称作为归档根）")
    pack.add_argument("-o", "--output", required=True, help="输出 .braid 路径")
    pack.add_argument("--block-size", type=int, default=DEFAULT_BLOCK_SIZE, help="每块原始字节数（默认 32768）")
    pack.add_argument("--effort", choices=("fast", "balanced", "intense"), default="balanced", help="LZ77 解析档位")
    pack.set_defaults(func=command_pack)

    unpack = sub.add_parser("unpack", help="校验并解包归档")
    unpack.add_argument("archive", help="归档路径；- 表示标准输入")
    unpack.add_argument("-d", "--dest", required=True, help="输出目录")
    unpack.add_argument("--force", action="store_true", help="允许覆盖已存在的普通文件")
    unpack.set_defaults(func=command_unpack)

    listing = sub.add_parser("list", help="列出归档条目（不扫描文件内容）")
    listing.add_argument("archive", help="归档路径；- 表示标准输入")
    listing.add_argument("--json", action="store_true", help="输出 JSON")
    listing.set_defaults(func=command_list)

    inspect = sub.add_parser("inspect", help="查看块、编码方法与 CRC32 账本")
    inspect.add_argument("archive", help="归档路径；- 表示标准输入")
    inspect.add_argument("--json", action="store_true", help="输出 JSON")
    inspect.set_defaults(func=command_inspect)

    verify = sub.add_parser("verify", help="完整解码并核验每个块与文件的 CRC32")
    verify.add_argument("archive", help="归档路径；- 表示标准输入")
    verify.add_argument("--json", action="store_true", help="输出 JSON")
    verify.set_defaults(func=command_verify)

    bench = sub.add_parser("bench", help="运行内置五样本基准（附 zlib/lzma 参照）")
    bench.add_argument("--block-size", type=int, default=DEFAULT_BLOCK_SIZE, help="块大小")
    bench.add_argument("--effort", choices=("fast", "balanced", "intense"), default="balanced", help="LZ77 解析档位")
    bench.add_argument("--json", action="store_true", help="输出 JSON")
    bench.set_defaults(func=command_bench)

    demo = sub.add_parser("demo", help="生成离线交互工作台（单文件 HTML）")
    demo.add_argument("-o", "--output", default="index.html", help="输出 HTML（默认 ./index.html）")
    demo.add_argument("--open", action="store_true", help="生成后用系统浏览器打开")
    demo.set_defaults(func=command_demo)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except (BraidError, OSError, ValueError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
