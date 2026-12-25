"""
cbz.py — 把抓好的漫畫另外存一份 CBZ（給平板、閱讀器用）

一話一個檔：<存放位置>/<漫畫名>/<話名>.cbz。CBZ 就是 ZIP，裡面是原圖，不重新壓縮，一個位元都不變。
原本的資料夾只讀不寫：補缺圖、換網站都要靠它。

每一話的狀態記在 cbz.json，跟下載紀錄分開。記的是「當時原圖有幾張、多大」，之後對不上就是要重轉：
  new    還沒轉          done   已轉               redo   轉完之後，原圖又補過或換過
  gone   轉過，但檔案不在了（多半是使用者搬走，不會自己重做）
  skip   使用者說不用轉    holes  中間少了頁，先不轉

Source.sure 是下載時確認過齊全的；沒有的多半是舊版或別的工具抓的，少了最後幾頁也看不出來，所以不會自動轉。
"""

from __future__ import annotations

import os
import re
import shutil
import threading
import time
import zipfile
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from xml.etree import ElementTree

from PySide6.QtCore import QObject, Signal

from . import safe_json
from .chapter_store import FRESH, MARKER, read_marker, safe_name
from .chapters import chapter_key
from .i18n import tr
from .image_check import HEAD, TAIL, looks_cut_off, looks_like_image

WAIT_DISK = 15.0            # 存放的磁碟沒接上時，隔幾秒再看一次
SAVE_EVERY = 5.0            # 轉檔中，紀錄最多隔幾秒存一次
SPARE = 200 * 1024 * 1024   # 至少留這麼多空間不要塞滿
MADE_BY = "MangaGet"
_IMAGE = re.compile(r"^(\d+)\.(jpe?g|png|webp|gif)$", re.IGNORECASE)
_BAD_XML = re.compile(r"[^\t\n\r\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]")


def place(folder) -> str:
    """漫畫資料夾 → 紀錄用的代號。換網站時網址會變，資料夾不會。"""
    return os.path.normcase(os.path.normpath(str(folder)))


def natural(name: str) -> list:
    """第2話 排在 第10話 前面。"""
    return [(0, float(x), "") if x.replace(".", "", 1).isdigit() else (1, 0.0, x) for x in re.split(r"(\d+(?:\.\d+)?)", name) if x]


# ---------- 原圖 ----------
@dataclass
class Source:
    """硬碟上的一話。"""
    folder: Path
    pages: list[tuple[int, str]] = field(default_factory=list)      # (頁碼, 檔名)，照頁碼排
    size: int = 0
    sure: bool = False              # 下載時確認過齊全
    since: float = 0.0              # 什麼時候確認的
    missing: list[int] = field(default_factory=list)                # 中間少的頁（網站本來就缺的不算）

    @property
    def name(self) -> str:
        return self.folder.name

    @property
    def sig(self) -> list[int]:
        return [len(self.pages), self.size]


def look(folder: Path) -> Source:
    s = Source(Path(folder))
    try:
        with os.scandir(folder) as entries:
            for e in entries:
                if e.name == MARKER:
                    s.sure, s.since = True, e.stat().st_mtime
                elif (m := _IMAGE.match(e.name)) and (size := e.stat().st_size):
                    s.pages.append((int(m[1]), e.name))
                    s.size += size
    except OSError:
        return s
    s.pages.sort()
    have = {n for n, _ in s.pages}
    marker = (read_marker(s.folder) if s.sure else None) or {}
    s.sure = bool(marker)
    if have:
        known = marker.get("site_missing")
        last = max(max(have), marker.get("images", 0))
        s.missing = sorted(set(range(1, last + 1)) - have - set(known if isinstance(known, list) else ()))
    return s


def look_all(comic: Path) -> list[Source] | None:
    """一部漫畫的每一話，照話數排；沒有圖的不算。資料夾不在回 None。"""
    try:
        with os.scandir(comic) as entries:
            folders = [Path(e.path) for e in entries if e.is_dir() and not e.name.endswith(FRESH)]
    except OSError:
        return None
    return sorted((s for s in map(look, folders) if s.pages), key=lambda s: natural(s.name))


# ---------- 紀錄 ----------
class CbzBook:
    """
    cbz.json：{"comics": {漫畫資料夾: {"dir": 放在哪個子資料夾, "auto": 自動轉, "since": 從什麼時候開始,
                                  "chapters": {話: {"file": 完整路徑, "sig": [張數, 大小]} 或 {"skip": true}}}},
               "pending": 還沒做完的 [漫畫, 話, 要不要強制重做 或 "move"]，邊做邊存，當機或停電也接得上}
    主執行緒和轉檔的執行緒都會用，所以全部上鎖。
    """

    def __init__(self, path: Path, logger=None):
        self.path, self.log = Path(path), logger or (lambda m: None)
        self._lock = threading.RLock()
        self._saved = 0.0
        data = safe_json.load(self.path, dict, self.log)
        comics = data.get("comics")
        self._comics: dict[str, dict] = {k: v for k, v in comics.items() if isinstance(v, dict)} if isinstance(comics, dict) else {}
        self.pending: list = data.get("pending") if isinstance(data.get("pending"), list) else []

    def save(self, soon: bool = False) -> None:
        """soon：剛存過就先不存，下次再一起。"""
        with self._lock:
            if soon and time.monotonic() - self._saved < SAVE_EVERY:
                return
            self._saved = time.monotonic()
            try:
                safe_json.save(self.path, {"comics": self._comics, "pending": self.pending})
            except Exception as exc:  # noqa: BLE001
                self.log(tr("[警告] 寫入 {file} 失敗: {reason}", file=self.path.name, reason=exc))

    def _comic(self, key: str) -> dict:
        c = self._comics.setdefault(key, {})
        if not isinstance(c.get("chapters"), dict):
            c["chapters"] = {}
        return c

    def auto(self, key: str) -> bool | None:
        """這部要不要自動轉；沒有特別設過回 None（照有沒有書籤決定）。"""
        with self._lock:
            return self._comics.get(key, {}).get("auto")

    def set_auto(self, key: str, on: bool) -> None:
        with self._lock:
            self._comic(key).update(auto=on, since=time.time())

    def since(self, key: str) -> float:
        with self._lock:
            return self._comics.get(key, {}).get("since", 0.0)

    def file(self, key: str, name: str) -> Path | None:
        with self._lock:
            f = (self._comics.get(key, {}).get("chapters") or {}).get(name, {}).get("file")
        return Path(f) if f else None

    def files(self) -> list[tuple[str, str, Path]]:
        """所有轉過的：(漫畫, 話, 檔案)。"""
        with self._lock:
            return [(k, n, Path(e["file"])) for k, c in self._comics.items()
                    for n, e in (c.get("chapters") or {}).items() if e.get("file")]

    def put(self, key: str, name: str, file: Path, sig: list[int]) -> None:
        with self._lock:
            self._comic(key)["chapters"][name] = {"file": str(file), "sig": sig}

    def moved(self, key: str, name: str, file: Path) -> None:
        with self._lock:
            self._comic(key)["chapters"][name]["file"] = str(file)

    def set_skip(self, key: str, names: list[str], skip: bool) -> None:
        """標成不用轉，或恢復。轉過的檔案和紀錄留著。"""
        with self._lock:
            chapters = self._comic(key)["chapters"]
            for n in names:
                e = chapters.setdefault(n, {})
                if skip:
                    e["skip"] = True
                else:
                    e.pop("skip", None)
                if not e:
                    del chapters[n]

    def folder_name(self, key: str, title: str) -> str:
        """這部的 CBZ 放在哪個子資料夾。兩部同名的分開放，之後改名也維持原本的。"""
        with self._lock:
            c = self._comic(key)
            if not c.get("dir"):
                taken = {os.path.normcase(o["dir"]) for k, o in self._comics.items() if k != key and o.get("dir")}
                name = first = safe_name(title)
                n = 2
                while os.path.normcase(name) in taken:
                    name, n = f"{first} ({n})", n + 1
                c["dir"] = name
            return c["dir"]

    def state(self, key: str, s: Source, exists=os.path.exists) -> str:
        with self._lock:
            e = dict((self._comics.get(key, {}).get("chapters") or {}).get(s.name) or {})
        if e.get("skip"):
            return "skip"
        if e.get("file") and e.get("sig") == s.sig:
            return "done" if exists(e["file"]) else "gone"
        if s.missing:
            return "holes"
        return "redo" if e.get("file") else "new"


class Files:
    """檔案在不在。一個資料夾只看一次，幾千話也很快。磁碟沒接上時當作還在，不要整排變成「檔案不在」。"""

    def __init__(self):
        self._dirs: dict[str, set[str] | None] = {}

    def __call__(self, file: str) -> bool:
        folder, name = os.path.split(file)
        if folder not in self._dirs:
            if not has_disk(folder):
                self._dirs[folder] = None
            else:
                try:
                    self._dirs[folder] = {os.path.normcase(n) for n in os.listdir(folder)}
                except OSError:
                    self._dirs[folder] = set()
        names = self._dirs[folder]
        return names is None or os.path.normcase(name) in names


def has_disk(folder) -> bool:
    """那個磁碟（或網路位置）接上了沒。"""
    return os.path.exists(Path(folder).anchor or ".")


# ---------- 打包 ----------
class Broken(Exception):
    """這一話的圖有問題，不能包。訊息是給人看的原因。"""


class Stopped(Exception):
    pass


def info_xml(comic: str, chapter: str, pages: int, web: str = "", summary: str = "") -> bytes:
    """ComicInfo.xml：Komga、Kavita 這類軟體會讀，自動帶出書名、第幾話和簡介。"""
    root = ElementTree.Element("ComicInfo")
    key = chapter_key(chapter)
    number = f"{key[2]:g}" if len(key) == 4 and key[0] == "" else ""
    volume = bool(number) and key[1] == "卷"
    for tag, text in (("Title", chapter), ("Series", comic), ("Number", "" if volume else number),
                      ("Volume", number if volume and "." not in number else ""), ("Summary", summary),
                      ("Notes", MADE_BY), ("Web", web), ("PageCount", str(pages))):
        if text:
            ElementTree.SubElement(root, tag).text = _BAD_XML.sub("", text)
    return ElementTree.tostring(root, encoding="utf-8", xml_declaration=True)


def _ext(head: bytes, name: str) -> str:
    """照內容決定副檔名：有的網站把 PNG 存成 .jpg，挑剔的閱讀器會打不開。"""
    for start, ext in ((b"\xff\xd8\xff", ".jpg"), (b"\x89PNG", ".png"), (b"GIF8", ".gif")):
        if head.startswith(start):
            return ext
    return ".webp" if head.startswith(b"RIFF") and head[8:12] == b"WEBP" else os.path.splitext(name)[1].lower()


def pack(s: Source, dest: Path, info: bytes, cancel: threading.Event) -> None:
    """包成 dest。先寫成 .part，讀回來檢查過才改成正式檔名，中途關掉不會留下壞的 CBZ。"""
    part = Path(f"{dest}.part")
    width = max(3, len(str(s.pages[-1][0])))
    try:
        with zipfile.ZipFile(part, "w", zipfile.ZIP_STORED) as z:
            seen: set[int] = set()
            for number, name in s.pages:
                if cancel.is_set():
                    raise Stopped
                if number in seen:          # 同一頁有兩種格式，只放一張
                    continue
                seen.add(number)
                file = s.folder / name
                data = file.read_bytes()
                head = data[:HEAD]
                # 下載時確認過的，網站上的原檔就算沒有結尾也照收（見 image_check.py）
                if not looks_like_image(head) or (not s.sure and looks_cut_off(head, data[-TAIL:], len(data))):
                    raise Broken(tr("第 {n} 頁的圖是壞的", n=number))
                when = time.localtime(max(file.stat().st_mtime, 315619200))         # ZIP 不能記 1980 年以前
                z.writestr(zipfile.ZipInfo(f"{number:0{width}d}{_ext(head, name)}", when[:6]), data)
            z.writestr("ComicInfo.xml", info)
        with zipfile.ZipFile(part) as z:
            if z.testzip() is not None or len(z.namelist()) != len(seen) + 1:
                raise Broken(tr("寫出來的檔案檢查沒過"))
        with open(part, "rb+") as f:
            os.fsync(f.fileno())
        os.replace(part, dest)
    except BaseException:
        part.unlink(missing_ok=True)
        raise


def made_from(file: Path, s: Source) -> str:
    """已經有同名的檔案：是同一份就回 "same"，是我們做的舊版回 "old"，別人的回 "other"。"""
    try:
        with zipfile.ZipFile(file) as z:
            ours = f"<Notes>{MADE_BY}</Notes>".encode() in z.read("ComicInfo.xml")
            sizes = [i.file_size for i in z.infolist() if i.filename != "ComicInfo.xml"]
    except (OSError, KeyError, zipfile.BadZipFile):
        return "other"
    return "other" if not ours else "same" if [len(sizes), sum(sizes)] == s.sig else "old"


# ---------- 排隊轉檔 ----------
@dataclass
class Job:
    key: str                # 哪部（place(漫畫資料夾)）
    title: str
    folder: Path            # 這一話的原圖
    web: str = ""
    summary: str = ""
    force: bool = False     # 使用者指定要轉：已經轉過、檔案不在的也重做
    auto: float | None = None       # 自動轉的：只轉確認齊全、而且在這個時間之後抓齊的


@dataclass
class Move:
    key: str
    name: str
    old: Path


class Maker(QObject):
    """
    一次轉一話，在自己的執行緒慢慢做，跟下載分開。清單空了執行緒就結束。
    changed(漫畫) 有一話有結果了；said(原文, 參數) 要告訴使用者的事；idle 全部做完或停下來了。
    """
    changed = Signal(str)
    said = Signal(str, dict)
    idle = Signal()

    def __init__(self, book: CbzBook, root: Path | None, logger=None):
        super().__init__()
        self.book, self.root, self.log = book, root, logger or (lambda m: None)
        self._jobs: deque = deque()
        self._now: Job | Move | None = None
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self.cancel = threading.Event()
        self.waiting = False            # 在等磁碟接上
        self.made = self.moved = self.failed = 0        # 這一輪轉好幾話、搬好幾話、幾話不成
        self.why: list[tuple[str, str, str]] = []       # 這一輪沒做成的（漫畫, 話, 原因）
        self.later: list = book.pending                 # 上次沒做完、這次還沒排進來的

    # ---- 主執行緒 ----
    def add(self, jobs: list) -> int:
        """排進去；已經在排的不重複。回傳真的加了幾個。"""
        with self._lock:
            have = {j.folder for j in (*self._jobs, self._now) if isinstance(j, Job)}
            fresh = [j for j in jobs if isinstance(j, Move) or j.folder not in have]
            self._jobs.extend(fresh)
            if fresh and self._thread is None:
                self.cancel = threading.Event()
                self.made = self.moved = self.failed = 0
                self.why = []
                self._thread = threading.Thread(target=self._run, args=(self.cancel,), name="CBZ", daemon=True)
                self._thread.start()
        return len(fresh)

    def left(self) -> int:
        with self._lock:
            return len(self._jobs) + (self._now is not None)

    def busy(self) -> dict[str, int]:
        """每部還有幾話在排。"""
        with self._lock:
            out: dict[str, int] = {}
            for j in (*self._jobs, self._now):
                if j is not None:
                    out[j.key] = out.get(j.key, 0) + 1
            return out

    def moving(self) -> bool:
        with self._lock:
            return isinstance(self._now, Move)

    def now(self) -> tuple[str, str]:
        with self._lock:
            j = self._now
        return ("", "") if j is None else (j.key, j.folder.name if isinstance(j, Job) else j.name)

    def stop(self, wait: float = 0) -> list:
        """停下來，回傳還沒做的。手上那一話會丟掉，不留半成品。"""
        with self._lock:
            rest = [j for j in (self._now, *self._jobs) if j is not None]
            self._jobs.clear()
            self.cancel.set()
            t = self._thread
        if t is not None and wait:
            t.join(wait)
        return rest

    def note(self, rest: list) -> None:
        """記下還沒做完的，下次打開接著做。"""
        self.book.pending = [[j.key, j.name, "move"] if isinstance(j, Move) else [j.key, j.folder.name, j.force]
                             for j in rest] + self.later

    def _keep(self, cancel: threading.Event, soon: bool) -> None:
        """邊做邊存。停下來之後要不要留，由叫停的人決定，這裡不能再改。"""
        with self._lock:
            rest = [j for j in (self._now, *self._jobs) if j is not None]
            if not cancel.is_set():
                self.note(rest)
        self.book.save(soon=soon)

    # ---- 轉檔的執行緒 ----
    def _run(self, cancel: threading.Event) -> None:
        self._keep(cancel, soon=False)
        while True:
            with self._lock:
                self._now = self._jobs.popleft() if self._jobs and not cancel.is_set() else None
                job = self._now
                if job is None:
                    self._thread = None
                    break
            try:
                self._ready(cancel)
                (self._carry if isinstance(job, Move) else self._make)(job, cancel)
            except Stopped:
                pass
            except Broken as exc:
                self._fail(job, exc)
                self._tell("CBZ《{title}》{name} 沒有轉：{reason}", title=job.title, name=job.folder.name, reason=exc)
            except _Full as exc:
                self.note(self.stop())          # 下次打開再試，那時可能已經清出空間
                self._tell("存放 CBZ 的磁碟快滿了，還差約 {n} MB，先停下來", n=max(1, round(exc.args[0] / 1e6)))
            except Exception as exc:  # noqa: BLE001  一話不成，不影響其他話
                self._fail(job, exc)
                if isinstance(job, Move):
                    self._tell("CBZ《{title}》{name} 沒有搬成：{reason}", title=job.old.parent.name, name=job.name, reason=exc)
                else:
                    self._tell("CBZ《{title}》{name} 沒有轉：{reason}", title=job.title, name=job.folder.name, reason=exc)
            self._keep(cancel, soon=True)
            self._emit(self.changed, job.key)
        self.waiting = False
        self._keep(cancel, soon=False)
        self._emit(self.idle)

    def _fail(self, job, exc) -> None:
        self.failed += 1
        self.why.append((job.old.parent.name, job.name, str(exc)) if isinstance(job, Move) else (job.title, job.folder.name, str(exc)))

    def _emit(self, signal, *args) -> None:
        try:
            signal.emit(*args)
        except RuntimeError:            # 視窗已經關了
            pass

    def _tell(self, text: str, **args) -> None:
        self.log(tr(text, **args))
        self._emit(self.said, text, args)

    def _ready(self, cancel: threading.Event) -> None:
        """存放的磁碟沒接上就等，不會改存到別的地方。"""
        while not has_disk(self.root):
            if not self.waiting:
                self.waiting = True
                self._tell("找不到存放 CBZ 的磁碟（{path}），接上後會自己繼續", path=str(self.root))
            if cancel.wait(WAIT_DISK):
                raise Stopped
        self.waiting = False

    def _room(self, size: int) -> None:
        at = self.root
        while not at.exists():
            at = at.parent
        short = size + SPARE - shutil.disk_usage(at).free
        if short > 0:
            raise _Full(short)

    def _make(self, job: Job, cancel: threading.Event) -> None:
        s = look(job.folder)
        if not s.pages:
            raise Broken(tr("資料夾裡沒有圖"))
        state = self.book.state(job.key, s)
        if job.auto is not None and not (s.sure and s.since >= job.auto):
            return
        if state in ("holes", "skip") or (not job.force and state not in ("new", "redo")):
            if job.force and state == "holes":
                raise Broken(tr("少了第 {pages} 頁", pages=[*s.missing[:10], *(["…"] if len(s.missing) > 10 else [])]))
            return
        self._room(s.size)
        mine = self.book.file(job.key, s.name)
        if mine and mine.exists():                      # 重轉的放回原本的位置，不要兩邊各一份
            folder, dest = mine.parent, mine
        else:
            folder = self.root / self.book.folder_name(job.key, job.title)
            folder.mkdir(parents=True, exist_ok=True)
            dest = folder / f"{safe_name(s.name)}.cbz"
        n = 2
        while dest.exists() and dest != mine:           # 紀錄不見了，或別人放的同名檔案
            kind = made_from(dest, s)
            if kind == "same" and not job.force:
                self.book.put(job.key, s.name, dest, s.sig)
                self.made += 1
                return
            if kind != "other":
                break
            dest, n = folder / f"{safe_name(s.name)} ({n}).cbz", n + 1
        pack(s, dest, info_xml(job.title, s.name, len(s.pages), job.web, job.summary), cancel)
        if look(job.folder).sig != s.sig:               # 包到一半原圖變了（正在補缺圖）：這份不算
            dest.unlink(missing_ok=True)
            raise Broken(tr("轉到一半，原圖正在更新"))
        self.book.put(job.key, s.name, dest, s.sig)
        self.made += 1

    def _carry(self, job: Move, cancel: threading.Event) -> None:
        """換存放位置時，把轉好的搬過去：先複製、比過大小，才刪掉舊的。"""
        if not job.old.exists():
            return
        dest = self.root / job.old.parent.name / job.old.name
        if dest == job.old:
            return
        size = job.old.stat().st_size
        self._room(size)
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not dest.exists():
            part = Path(f"{dest}.part")
            try:
                shutil.copy2(job.old, part)
                if part.stat().st_size != size:
                    raise OSError(tr("寫出來的檔案檢查沒過"))
                os.replace(part, dest)
            finally:
                part.unlink(missing_ok=True)
        elif dest.stat().st_size != size:
            raise OSError(tr("新的位置已經有同名但不一樣的檔案"))
        self.book.moved(job.key, job.name, dest)
        self.moved += 1
        try:
            job.old.unlink()
        except OSError as exc:              # 多半是閱讀器正開著。新位置那份已經好了，不算失敗
            self._tell("CBZ《{title}》{name} 搬好了，但舊的檔案刪不掉，要自己刪：{reason}",
                       title=job.old.parent.name, name=job.name, reason=exc)
            return
        try:
            job.old.parent.rmdir()          # 搬空了才刪得掉
        except OSError:
            pass


class _Full(Exception):
    """磁碟空間不夠，還差多少 bytes。"""
