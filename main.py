"""
main.py — MangaGet 進入點

免安裝設計：所有可寫資料（sites/ 設定、下載檔）都放在 exe 同目錄，
不寫入使用者 AppData，符合「一包帶著走」的 portable 需求。

PyInstaller --onedir 佈局說明：打包進來的資料位於 sys._MEIPASS
（即 _internal/），但我們希望 sites/ 與 plugins/ 攤在 exe 旁邊供使用者編輯，
因此首次啟動時把打包內的預設「種」到 exe 目錄，之後從那裡讀寫。
"""

from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path

# 註：PyInstaller 的動態 plugin 相依已移交 MangaGet.spec 於建置期掃描注入
# （hiddenimports），本檔不再需要任何 import 錨點。建置期關注點歸建置設定檔。


def get_base_dir() -> Path:
    """可寫的基準目錄。frozen 時為 exe 所在目錄，開發時為原始碼目錄。"""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).parent


def get_resource_dir() -> Path:
    """打包內唯讀資源目錄。frozen 時為 sys._MEIPASS（_internal/），開發時同 base。"""
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", get_base_dir()))
    return Path(__file__).parent


# 舊版內建、且使用者沒動過的檔案（SHA-256）。直接把新版蓋到舊資料夾時，這些可以安全換新；
# 雜湊對不上代表使用者改過，一律保留。日後改內建 plugin 時，把舊檔雜湊加進來。
_OLD_BUILTIN = {
    "dm5.py": {"4a26d3af96fe5ddfcff499caecba6a16dce79050b6cd1eaf0850f3a779c674c0",   # v6-v8
               "4b7ecefddaebc0f47a1169ecdc5743563edd9f01783fe280527924513c5dfa22",   # v9
               "7e05311d0aab434725ae68245dd3ec4e439ec0693d6be1a21f751f1b6b4e5abb",   # v10-v13
               "4c6cf5cb40fbea66a429e91aba703b1987cdc847490c5f8c59dab2eef27f6991",   # v14-v16
               "b3d3bad2f022608f8d74e4417e7cf795a21be9d6e88197e042b15f57ee92aab7",   # v17
               "c6c07913adcac492ed8a94ca33b59db77a610ec833567bad47012eac0a328d39",   # v18-v20
               "917c091f1824613be440d439adf83b295835146e05d0ce450e132bafc52ca1be",   # v21
               "4346f8e39ed226a805e04e864d8db2431caa4688944dd3e67dc136874fde0fca"},  # v22
    "eightcomic.py": {"16914f9213abf888b72a0b1120f588cdb6a1dd0f91c803dc77e10865beef88e9",   # v14-v16
                      "58f9ce207f0a40a6827a204d6d2c564259cf36378ec26b59cd3a0a371556184c",   # v17-v20
                      "046f7582ec7bd41a47224ba725f5ad3af6f98ce0cf27a16fd1910588343f943e",   # v21
                      "6c9ef552744995e39a7ddea96de09d7eb641f367de43d0f1704198717a253261"},  # v22
}


def _is_old_builtin(path: Path) -> bool:
    import hashlib
    known = _OLD_BUILTIN.get(path.name)
    if not known:
        return False
    # 換行一律當成 LF 來算：公開的 v20 是在 GitHub 的 Windows 上打包的，換行符號被換成 CRLF
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest() in known


def seed_portable_data(base_dir: Path, resource_dir: Path) -> None:
    """
    首次啟動時把打包內的 sites/ 與 plugins/ 複製到 exe 旁邊（若尚未存在）。
    已存在的檔案不覆寫，保留使用者的編輯（例外：沒改過的舊版內建 plugin 會換新）。開發環境下 source==target，自動略過。

    放過哪些檔案會記在各資料夾的 _installed.json。放過、現在卻不在，代表使用者刪掉了，不再補回來
    （v14 以前每次啟動都補，刪掉的網站會自己長回來）。想還原內建檔案，刪掉 _installed.json 再重開即可。
    """
    if base_dir.resolve() == resource_dir.resolve():
        return  # 開發環境，無需 seeding
    for sub in ("sites", "plugins"):
        source = resource_dir / sub
        target = base_dir / sub
        if not source.exists():
            continue
        target.mkdir(parents=True, exist_ok=True)
        record = target / "_installed.json"
        try:
            installed = set(json.loads(record.read_text(encoding="utf-8")))
        except (OSError, ValueError, TypeError):
            installed = set()           # 第一次用 v15：當作都沒放過，缺的補齊一次
        shipped = {item.name: item for item in source.iterdir() if item.is_file()}
        for name, item in shipped.items():
            dest = target / name
            if _is_old_builtin(dest) if dest.exists() else name not in installed:
                shutil.copy2(item, dest)
        if not installed >= shipped.keys():
            try:
                record.write_text(json.dumps(sorted(installed | shipped.keys())), encoding="utf-8")
            except OSError:
                pass                    # 唯讀資料夾：沒記到只會多補一次，不影響使用


def main() -> int:
    base_dir = get_base_dir()
    resource_dir = get_resource_dir()
    sys.path.insert(0, str(base_dir))

    # 最先初始化檔案日誌與全域例外攔截，確保之後任何錯誤都留得下證據
    from core import moving
    from core.applog import init_logging, install_qt_message_handler
    moving.rename_logs(base_dir)
    logger = init_logging(base_dir)
    install_qt_message_handler()   # Qt 自己的警告也寫進 log（windowed 模式沒有主控台）

    from PySide6.QtWidgets import QApplication
    from gui.main_window import MainWindow
    from gui import theme

    app = QApplication(sys.argv)
    app.setStyle("Fusion")          # 各版 Windows 外觀一致，樣式表才不會被系統主題干擾
    app.setWindowIcon(theme.app_icon())
    if sys.platform == "win32":     # 讓工作列用我們的圖示，而不是 Python 的
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("MangaGet.App")
        except Exception:  # noqa: BLE001
            pass
    from core.one_copy import OneCopy
    only = OneCopy(base_dir)
    if not only.take():
        logger.info("這個資料夾的 MangaGet 已經開著，不再開第二個")
        if not only.show_other():
            from PySide6.QtWidgets import QMessageBox
            QMessageBox.information(None, "MangaGet", only.message())
        return 0
    if getattr(sys, "frozen", False) and moving.drop_old_exe(base_dir):
        logger.info("已收掉改名前的 %s", moving.OLD_EXE)
    from gui.upgrade import offer_old_data
    offer_old_data(base_dir, logger)

    # 首次啟動：把打包內的預設設定種到 exe 旁邊（可編輯、可持久）
    seed_portable_data(base_dir, resource_dir)

    # 讓解析引擎優先從 exe 旁邊的 plugins/ 載入外掛（使用者可自行新增，免重打包）
    from core import parser_engine
    parser_engine.set_plugin_dir(base_dir / "plugins")

    window = MainWindow(base_dir)
    window.show()
    try:
        code = app.exec()
    except Exception:  # noqa: BLE001
        logger.critical("app.exec() 崩潰", exc_info=True)
        raise
    if window.still_busy():
        # 網站沒回應時，背景執行緒可能還要等一分多鐘才放棄。設定與圖片都是寫完才換上正式檔名，
        # 日誌也已寫入硬碟，所以直接結束是安全的，不留一個看不見的程式在背景。
        logger.info("網站沒有回應，不再等待，直接結束程式")
        os._exit(code)
    return code


if __name__ == "__main__":
    sys.exit(main())
