"""自动连续写作：给一个想法，自动拆章、逐章接续（带前文记忆）、合成全书。

运行在后台线程里，通过 status() 查询进度，stop() 请求在下一章开始前停止。
"""
from __future__ import annotations

import threading
import time
from datetime import datetime, timedelta
from typing import Any

from .config import Config
from .mining import NovelMiner
from .prompts import AUTO_CHAPTER_TEMPLATE
from .retrieval import retrieve_materials
from .studio import Studio

_LOCK = threading.Lock()
_STOP = threading.Event()
_JOB: dict[str, Any] = {
    "running": False,
    "phase": "空闲",
    "done": 0,
    "total": 0,
    "words": 0,
    "message": "",
    "project_id": None,
    "work_id": None,
    "export": "",
    "error": "",
    "started_at": "",
    "finished_at": "",
}


def status() -> dict[str, Any]:
    with _LOCK:
        return dict(_JOB)


def _set(**kwargs: Any) -> None:
    with _LOCK:
        _JOB.update(kwargs)


def stop() -> bool:
    if not _JOB["running"]:
        return False
    _STOP.set()
    _set(message="已请求停止，将在当前章节写完后停下")
    return True


def start(params: dict[str, Any]) -> dict[str, Any]:
    with _LOCK:
        if _JOB["running"]:
            raise RuntimeError("已有自动写作任务在进行中")
    _STOP.clear()
    _set(
        running=True, phase="准备中", done=0, total=0, words=0,
        message="正在启动…", project_id=params.get("project_id"),
        work_id=None, export="", error="",
        started_at=datetime.now().isoformat(timespec="seconds"), finished_at="",
    )
    t = threading.Thread(target=_run, args=(params,), daemon=True)
    t.start()
    return status()


def _run(params: dict[str, Any]) -> None:
    try:
        cfg = Config.from_env()
        miner = NovelMiner(cfg)
        studio = Studio(miner.store)

        title = str(params.get("title") or "未命名作品")
        idea = str(params.get("idea") or "")
        genre = str(params.get("genre") or "不限")
        count = max(1, min(60, int(params.get("chapters") or 5)))
        words = max(200, min(3000, int(params.get("words") or 800)))
        book_id = params.get("book_id")
        extra = str(params.get("extra") or "")

        # 1. 项目
        _set(phase="建立项目")
        pid = params.get("project_id")
        if pid:
            p = studio.get_project(int(pid))
            if not p:
                pid = None
        if not pid:
            pid = studio.ensure_project(
                title, idea=idea, genre=genre, planned_chapters=count,
                volumes=1, status="创作中", book_id=book_id,
                subtitle=str(params.get("subtitle") or ""),
            )
        pid = int(pid)
        studio.update("projects", pid, {"idea": idea, "genre": genre, "planned_chapters": count})
        _set(project_id=pid)

        # 2. 素材
        _set(phase="检索素材")
        query = " ".join([title, idea, genre])
        mats = retrieve_materials(miner.store, query, limit=12, book_id=book_id)
        material_text = "\n".join(f"- [{m['kind']}] {m['content']}" for m in mats) or "（暂无素材）"

        # 3. 大纲
        _set(phase="生成大纲", message="正在规划全书结构…")
        outline = miner.make_outline(title, idea, genre, count, mats)
        outline_wid = miner.store.add_work(title, "大纲", outline)
        chapters = studio.set_chapters_from_outline(pid, outline, limit=count)
        if not chapters:
            chapters = []
            for i in range(1, count + 1):
                cid = studio.add("chapters", {
                    "project_id": pid, "no": i, "title": f"第{i}章",
                    "goal": "推进主线" if i > 1 else "交代人物与开端",
                })
                chapters.append({"id": cid, "no": i, "title": f"第{i}章", "goal": "推进主线"})
        studio.populate_from_materials(pid, book_id, planned=count)

        # 大纲节选：当前章前后各 2 行
        lines = [ln.strip() for ln in outline.splitlines() if "章" in ln and ("第" in ln or "-" in ln)]

        _set(total=len(chapters), phase="逐章写作", message="大纲就绪，开始写第 1 章")

        # 4. 逐章接续
        previous_text = ""
        done = 0
        total_words = 0
        for ch in chapters:
            if _STOP.is_set():
                _set(message="已停止（保留已写章节）")
                break
            no = ch["no"]
            _set(message=f"正在写第 {no}/{len(chapters)} 章：{ch['title']}")

            cs = studio.list("characters", pid)
            characters = "、".join(f"{c['name']}（{c['role']}）" for c in cs[:10]) or "（尚未登记）"
            fs = [f for f in studio.list("foreshadows", pid) if f["status"] != "已回收"]
            foreshadows = "\n".join(
                f"- 第{f['planted']}章埋下、计划第{f['planned_recover']}章回收：{f['content']}" for f in fs[:6]
            ) or "（无）"
            excerpt = "\n".join(lines[max(0, no - 3): no + 2]) or outline[:600]

            prompt = AUTO_CHAPTER_TEMPLATE.format(
                title=title, genre=genre, chapter_no=no, chapter_title=ch["title"],
                goal=ch["goal"] or "推进主线", outline_excerpt=excerpt,
                previous_excerpt=previous_text[-1000:] or "（这是第一章，尚无前文）",
                characters=characters, foreshadows=foreshadows,
                materials=material_text, extra=extra or "无", words=words,
            )
            text = miner._generate(prompt, max_tokens=min(2600, max(600, words * 2)))  # noqa: SLF001
            if not text:
                text = "（本地模型未就绪，本章未生成。）"
            wid = miner.store.add_work(f"{title} 第{no}章 {ch['title']}", "正文", text)
            studio.update("chapters", ch["id"], {"status": "已起草", "words": len(text), "work_id": wid})
            for f in fs:
                if f["planted"] == no:
                    studio.update("foreshadows", f["id"], {"status": "已推进"})
                elif f["planned_recover"] == no:
                    studio.update("foreshadows", f["id"], {"status": "已回收"})
            sched = studio.list("schedule", pid)
            if sched:
                studio.update("schedule", sched[-1]["id"], {
                    "publish_date": (datetime.now() + timedelta(days=7)).strftime("%Y-%m-%d"),
                    "chapter_title": f"第{no}章 {ch['title']}",
                    "target_words": words,
                })
            previous_text = text
            done += 1
            total_words += len(text)
            _set(done=done, words=total_words)

        # 5. 合成全书
        _set(phase="合成全书", message="正在合并章节并导出…")
        written = [c for c in studio.list("chapters", pid) if c.get("work_id")]
        parts = [f"# {title}\n", f"> {genre}　|　共 {len(written)} 章　|　{total_words} 字\n"]
        for c in written:
            w = miner.store.get_work(c["work_id"])
            if w:
                parts.append(f"\n\n## 第{c['no']}章 {c['title']}\n\n{w['content']}\n")
        book_wid = miner.store.add_work(title, "全书", "".join(parts))
        export_path = ""
        try:
            export_path = str(miner.store.export_work(book_wid))
        except Exception:
            pass
        studio.update("projects", pid, {"status": "创作中"})
        _set(
            phase="完成", work_id=book_wid, export=export_path,
            message=f"已自动写完 {done} 章，共 {total_words} 字，全书已保存并导出",
        )
    except Exception as exc:  # 后台线程必须吞掉异常，写进状态供界面读取
        _set(phase="出错", error=str(exc), message=f"出错了：{exc}")
    finally:
        _set(running=False, finished_at=datetime.now().isoformat(timespec="seconds"))
