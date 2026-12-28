"""
applog.py — MangaGet 檔案日誌與全域例外攔截

目的：讓「大量下載時整個程式結束」這類當機留下可追查的證據。
- 所有 _log 訊息同時寫到 exe 旁的 mangaget.log（輪替，避免無限膨脹）
- 安裝全域例外攔截：主執行緒與背景執行緒的未捕捉例外都寫進 log，
  而不是讓程式無聲無息地終止。
"""

from __future__ import annotations

import logging
import sys
import threading
import traceback
from datetime import datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path

from . import VERSION

_logger: logging.Logger | None = None


def stamp(at: float | None = None) -> str:
    """日誌的時間，帶時區：2026-12-27 13:55:47+08:00。前 19 個字跟以前一樣，健檢靠它認時間（core/health.py）。"""
    return (datetime.now() if at is None else datetime.fromtimestamp(at)).astimezone().isoformat(" ", "seconds")


class _Lines(logging.Formatter):
    def formatTime(self, record, datefmt=None) -> str:  # noqa: N802
        return stamp(record.created)


def init_logging(base_dir: Path) -> logging.Logger:
    """初始化檔案 logger 並安裝全域例外攔截。回傳 logger。"""
    global _logger
    if _logger is not None:
        return _logger

    logger = logging.getLogger("mangaget")
    logger.setLevel(logging.DEBUG)
    logger.propagate = False

    log_path = base_dir / "mangaget.log"
    try:
        handler = RotatingFileHandler(
            log_path, maxBytes=2_000_000, backupCount=3, encoding="utf-8")

        # 內建的 handler 每寫一行就交給 Windows，程式被強制終止或當掉也不會少。
        # 不要再逼硬碟馬上寫入（fsync）：只有整台電腦斷電才有差，卻讓每一行都要等硬碟。
    except Exception:  # noqa: BLE001
        handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(_Lines("%(asctime)s [%(levelname)s] %(threadName)s: %(message)s"))
    logger.addHandler(handler)

    # 主執行緒未捕捉例外
    def _excepthook(exc_type, exc_value, exc_tb):
        logger.critical("未捕捉例外（主執行緒）:\n%s",
                        "".join(traceback.format_exception(exc_type, exc_value, exc_tb)))
        sys.__excepthook__(exc_type, exc_value, exc_tb)

    sys.excepthook = _excepthook

    # 背景執行緒未捕捉例外（Python 3.8+）
    def _thread_excepthook(args):
        logger.critical("未捕捉例外（執行緒 %s）:\n%s", args.thread.name if args.thread else "?",
                        "".join(traceback.format_exception(
                            args.exc_type, args.exc_value, args.exc_traceback)))

    if hasattr(threading, "excepthook"):
        threading.excepthook = _thread_excepthook

    _enable_crash_dump(base_dir, logger)

    logger.info("==== MangaGet v%s 啟動，日誌檔: %s ====", VERSION, log_path)
    _logger = logger
    return logger


# faulthandler 寫入的檔案必須整個程式生命週期都開著，否則當機時無處可寫
_crash_file = None


def _enable_crash_dump(base_dir: Path, logger: logging.Logger) -> None:
    """
    C 層當機（segfault / abort）時，把「每條執行緒當下在跑哪一行 Python」寫進
    exe 旁的 mangaget_crash.log。

    為什麼需要：sys.excepthook / threading.excepthook 只攔得到 Python 例外；
    Qt 元件被背景執行緒碰壞這種 C 層毀損，程式是直接被作業系統殺掉，
    mangaget.log 只會停在最後一筆正常訊息，看不出死在哪——這就是 v6「無聲死亡」
    一直查不到的原因。v8 的根因正是靠 faulthandler 的 stack 一眼定位的。
    """
    global _crash_file
    import faulthandler
    import os
    crash_path = base_dir / "mangaget_crash.log"
    try:
        # 超過 1MB 就清掉重來，避免無限膨脹
        if crash_path.exists() and crash_path.stat().st_size > 1_000_000:
            crash_path.unlink()
        _crash_file = open(crash_path, "a", encoding="utf-8")  # noqa: SIM115  程式開著就要一直開著，當掉時才寫得進去
        _crash_file.write(f"\n=== 啟動 {stamp()} pid={os.getpid()} ===\n")
        _crash_file.flush()
        faulthandler.enable(file=_crash_file, all_threads=True)
    except Exception as exc:  # noqa: BLE001
        logger.warning("無法啟用 crash dump（faulthandler）: %s", exc)


_qt_handler = None  # 保留參考，避免被回收


def install_qt_message_handler() -> None:
    """
    把 Qt 自己的警告（例如「QThread 被銷毀時仍在執行」「不能從別的執行緒建立子物件」）
    導進 mangaget.log。打包成 --windowed 後沒有主控台，這些訊息原本會直接消失。
    需在建立 QApplication 之前或之後呼叫皆可。
    """
    global _qt_handler
    try:
        from PySide6.QtCore import QtMsgType, qInstallMessageHandler
    except Exception:  # noqa: BLE001
        return
    log = get_logger()

    def _handler(mode, context, message):
        try:
            if mode in (QtMsgType.QtCriticalMsg, QtMsgType.QtFatalMsg):
                log.critical("[Qt] %s", message)
            elif mode == QtMsgType.QtWarningMsg:
                log.warning("[Qt] %s", message)
            else:
                log.debug("[Qt] %s", message)
            if "platform plugin" in message and sys.stderr is not None:
                print(message, file=sys.stderr, flush=True)     # 視窗打不開（Linux 少裝元件）：只寫進日誌的話，從終端機開的人什麼都看不到
        except Exception:  # noqa: BLE001
            pass  # message handler 內絕不能丟例外

    _qt_handler = _handler
    qInstallMessageHandler(_handler)


def get_logger() -> logging.Logger:
    """取得 logger（若未初始化，回退到一個輸出到 stderr 的臨時 logger）。"""
    if _logger is not None:
        return _logger
    fallback = logging.getLogger("mangaget.fallback")
    if not fallback.handlers:
        h = logging.StreamHandler(sys.stderr)
        fallback.addHandler(h)
        fallback.setLevel(logging.INFO)
    return fallback


def memory_text() -> str:
    """給日誌看的記憶體說明；取不到程式用量時明講，不再印出 -1035MB 這種暗號。"""
    mb = memory_mb()
    if mb >= 0:
        return f"{mb:.0f}MB"
    if mb <= -1000:
        return f"讀不到（整台電腦已用 {-mb - 1000:.0f}%）"
    return "讀不到"


def memory_mb() -> float:
    """
    回傳目前行程的記憶體用量（MB）。多重退路，PyInstaller exe 環境也盡量取到值；
    全部失敗才回 -1。用於診斷是否記憶體洩漏。
    """
    import os

    # 退路 1：psutil（若環境剛好有）
    try:
        import psutil  # type: ignore[import-untyped]
        return psutil.Process(os.getpid()).memory_info().rss / (1024 * 1024)
    except Exception:  # noqa: BLE001
        pass

    if sys.platform == "win32":
        # 退路 2：GetProcessMemoryInfo（psapi）—— K32 前綴版對 exe 較穩
        try:
            import ctypes
            from ctypes import wintypes

            class PMC(ctypes.Structure):
                _fields_ = [
                    ("cb", wintypes.DWORD),
                    ("PageFaultCount", wintypes.DWORD),
                    ("PeakWorkingSetSize", ctypes.c_size_t),
                    ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t),
                    ("PeakPagefileUsage", ctypes.c_size_t),
                ]
            counters = PMC()
            counters.cb = ctypes.sizeof(PMC)
            # 一定要宣告型態：handle 在 64 位元 Windows 是 64 位元，不宣告的話
            # ctypes 會當成 32 位元 int 傳，Windows 收到無效 handle 就拒絕回答。
            k32 = ctypes.WinDLL("kernel32", use_last_error=True)
            k32.GetCurrentProcess.argtypes = []
            k32.GetCurrentProcess.restype = wintypes.HANDLE
            handle = k32.GetCurrentProcess()
            # 先試 kernel32.K32GetProcessMemoryInfo（Win7+ 內建，exe 環境較可靠）
            fn = getattr(k32, "K32GetProcessMemoryInfo", None)
            if fn is None:
                fn = ctypes.WinDLL("psapi").GetProcessMemoryInfo
            fn.argtypes = [wintypes.HANDLE, ctypes.POINTER(PMC), wintypes.DWORD]
            fn.restype = wintypes.BOOL
            if fn(handle, ctypes.byref(counters), counters.cb):
                return counters.WorkingSetSize / (1024 * 1024)
        except Exception:  # noqa: BLE001
            pass

        # 退路 3：GlobalMemoryStatusEx 取不到 process 級，但至少能記錄系統可用記憶體
        try:
            import ctypes
            from ctypes import wintypes

            class MSX(ctypes.Structure):
                _fields_ = [
                    ("dwLength", wintypes.DWORD),
                    ("dwMemoryLoad", wintypes.DWORD),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]
            stat = MSX()
            stat.dwLength = ctypes.sizeof(MSX)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
                # 回傳負數表示「這是系統已用%」，讓 log 至少有東西看（-1000 代表無 process 級數據）
                return -1000.0 - stat.dwMemoryLoad  # 例：-1085 = 系統記憶體用了 85%
        except Exception:  # noqa: BLE001
            pass
    else:
        try:
            with open(f"/proc/{os.getpid()}/status") as f:
                for line in f:
                    if line.startswith("VmRSS:"):
                        return int(line.split()[1]) / 1024
        except Exception:  # noqa: BLE001
            pass
    return -1.0
