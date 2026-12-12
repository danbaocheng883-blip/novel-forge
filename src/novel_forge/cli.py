from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .config import Config
from .llm import LocalLLM
from .mining import NovelMiner
from .reader import read_text
from .retrieval import format_materials, retrieve_materials
from .store import Store


def _print_json(data: object) -> None:
    import json

    print(json.dumps(data, ensure_ascii=False, indent=2))


def _miner() -> NovelMiner:
    return NovelMiner(Config.from_env())


def cmd_status(args: argparse.Namespace) -> int:
    cfg = Config.from_env()
    llm = LocalLLM(cfg)
    store = Store(cfg)
    print(f"模型目录：{llm.model_path}")
    print(f"模型可用：{'是' if llm.is_ready() else '否'}")
    print(f"数据目录：{cfg.data_dir}")
    print(f"已导入小说：{len(store.list_books())} 本")
    print(f"素材条目：{len(store.list_materials())} 条")
    print(f"作品草稿：{len(store.list_works())} 篇")
    return 0


def cmd_import(args: argparse.Namespace) -> int:
    path = Path(args.file).expanduser()
    text = read_text(path)
    title = args.title or path.stem
    store = Store(Config.from_env())
    book_id = store.import_book(title, text, str(path.resolve()))
    print(f"已导入《{title}》，ID={book_id}，{len(text)} 字")
    return 0


def cmd_books(args: argparse.Namespace) -> int:
    _print_json(_miner().store.list_books())
    return 0


def cmd_learn(args: argparse.Namespace) -> int:
    miner = _miner()
    result = miner.learn_book(
        args.book_id,
        max_chunks=args.max_chunks,
        progress=lambda i, n, msg: print(f"\r{msg}", end="", flush=True),
    )
    print()
    _print_json(result)
    return 0


def cmd_materials(args: argparse.Namespace) -> int:
    _print_json(_miner().store.list_materials(kind=args.kind, book_id=args.book_id)[: args.limit])
    return 0


def cmd_outline(args: argparse.Namespace) -> int:
    miner = _miner()
    materials = retrieve_materials(
        miner.store,
        f"{args.title} {args.idea} {args.genre}",
        limit=12,
        book_id=args.book_id,
    )
    text = miner.make_outline(args.title, args.idea, args.genre, args.chapters, materials)
    if args.save:
        work_id = miner.store.add_work(args.title, "大纲", text)
        print(f"已保存大纲，作品 ID={work_id}\n")
    print(text)
    return 0


def cmd_chapter(args: argparse.Namespace) -> int:
    miner = _miner()
    materials = retrieve_materials(
        miner.store,
        f"{args.title} {args.chapter_title} {args.goal} {args.extra}",
        limit=10,
        book_id=args.book_id,
    )
    text = miner.write_chapter(
        args.title,
        args.chapter_no,
        args.chapter_title,
        args.goal,
        args.extra,
        args.words,
        materials,
    )
    if args.save:
        work_id = miner.store.add_work(f"{args.title} 第{args.chapter_no}章", "正文", text)
        print(f"已保存正文，作品 ID={work_id}\n")
    print(text)
    return 0


def cmd_works(args: argparse.Namespace) -> int:
    _print_json(_miner().store.list_works(kind=args.kind))
    return 0


def cmd_export(args: argparse.Namespace) -> int:
    path = _miner().store.export_work(args.work_id)
    print(path)
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    from .web import serve

    serve(args.host, args.port, open_browser=args.open)
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="novel-forge",
        description="离线小说阅读学习与创作工作台（所有数据只保存在本机）",
    )
    sub = p.add_subparsers(dest="command", required=True)

    sub.add_parser("status", help="查看模型与数据状态").set_defaults(func=cmd_status)

    imp = sub.add_parser("import", help="导入 txt/md/epub 小说")
    imp.add_argument("file")
    imp.add_argument("--title")
    imp.set_defaults(func=cmd_import)

    sub.add_parser("books", help="列出书库").set_defaults(func=cmd_books)

    learn = sub.add_parser("learn", help="阅读小说并提取素材")
    learn.add_argument("book_id", type=int)
    learn.add_argument("--max-chunks", type=int)
    learn.set_defaults(func=cmd_learn)

    mats = sub.add_parser("materials", help="查看素材库")
    mats.add_argument("--kind")
    mats.add_argument("--book-id", type=int)
    mats.add_argument("--limit", type=int, default=50)
    mats.set_defaults(func=cmd_materials)

    out = sub.add_parser("outline", help="基于素材生成大纲")
    out.add_argument("--title", required=True)
    out.add_argument("--idea", default="")
    out.add_argument("--genre", default="")
    out.add_argument("--chapters", type=int, default=12)
    out.add_argument("--book-id", type=int)
    out.add_argument("--save", action="store_true")
    out.set_defaults(func=cmd_outline)

    ch = sub.add_parser("chapter", help="生成章节正文")
    ch.add_argument("--title", required=True)
    ch.add_argument("--chapter-no", type=int, default=1)
    ch.add_argument("--chapter-title", default="开端")
    ch.add_argument("--goal", default="")
    ch.add_argument("--extra", default="")
    ch.add_argument("--words", type=int, default=1500)
    ch.add_argument("--book-id", type=int)
    ch.add_argument("--save", action="store_true")
    ch.set_defaults(func=cmd_chapter)

    works = sub.add_parser("works", help="列出作品")
    works.add_argument("--kind")
    works.set_defaults(func=cmd_works)

    exp = sub.add_parser("export", help="导出作品为 Markdown")
    exp.add_argument("work_id", type=int)
    exp.set_defaults(func=cmd_export)

    serve_p = sub.add_parser("serve", help="启动本地网页界面")
    serve_p.add_argument("--host", default="127.0.0.1")
    serve_p.add_argument("--port", type=int, default=8765)
    serve_p.add_argument("--open", action="store_true", help="启动后自动打开浏览器")
    serve_p.set_defaults(func=cmd_serve)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except Exception as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
