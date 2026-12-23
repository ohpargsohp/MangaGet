"""
task_store.py — 關掉程式後，還沒下載完的任務要留著

只存沒下載完的任務；已完成的在「歷史」裡就找得到。
下載進度不必存：重新開始時，已確認齊全的話會直接跳過，沒齊的只補缺的圖。
"""

from __future__ import annotations

import re
from pathlib import Path

from .download_manager import DownloadTask, TaskState
from .i18n import tr
from .parser_engine import Chapter

INTERRUPTED = "上次關閉程式時還沒下載完"


def dump(tasks: list[DownloadTask]) -> list[dict]:
    return [{
        "site": t.cfg.key, "title": t.title, "url": t.source_url, "path": str(t.out_dir),
        "chapters": [[c.title, c.url] for c in t.chapters],
        "state": t.state.name, "message": t.message, "args": t.message_args, "done": t.done_chapters,
        # 還原後沒有按繼續就又關掉的，也算還沒接續，下次仍要提醒
        "interrupted": t.state == TaskState.RUNNING or t._submitted or t.message == INTERRUPTED,
    } for t in tasks if t.state != TaskState.DONE]


def restore(records: list, sites: dict, log=None) -> tuple[list[DownloadTask], list[DownloadTask], list]:
    """
    回傳（全部任務, 其中下載到一半被中斷的, 找不到站台而無法還原的原始記錄）。
    最後一項要原樣存回去：站台設定可能只是暫時寫錯，修好後任務還在。
    """
    log = log or (lambda m: None)
    tasks, interrupted, orphans = [], [], []
    for r in records:
        try:
            cfg = sites.get(r["site"])
            if cfg is None:
                orphans.append(r)
                log(tr("任務《{title}》的網站設定「{site}」不見了，先保留，設定回來後重開就會出現",
                       title=r["title"], site=r["site"]))
                continue
            t = DownloadTask(cfg=cfg, title=str(r["title"]), chapters=[Chapter(str(a), str(b)) for a, b in r["chapters"]],
                             out_dir=Path(r["path"]), source_url=str(r.get("url", "")))
            t.done_chapters = max(0, min(int(r.get("done", 0)), t.total_chapters))
            state = TaskState[r.get("state", "QUEUED")]
            if r.get("interrupted") or state == TaskState.RUNNING:
                t.state, t.message = TaskState.STOPPED, INTERRUPTED
                interrupted.append(t)
            else:
                t.state, t.message, t.message_args = state, str(r.get("message", "")), dict(r.get("args") or {})
                if old := re.match(r"(\d+) 章未確認齊全", t.message):     # v16 存的是組好的句子
                    t.say("{n} 章未確認齊全，按「全部開始」可再補", n=int(old[1]))
            tasks.append(t)
        except (KeyError, TypeError, ValueError, AttributeError) as exc:
            log(tr("[警告] 有一筆任務記錄讀不懂，已略過: {reason}", reason=repr(exc)))
    return tasks, interrupted, orphans
