"""
main.py — MangaGet 進入點

免安裝設計：所有可寫資料（sites/ 設定、下載檔）都放在 exe 同目錄，
不寫入使用者 AppData，符合「一包帶著走」的 portable 需求。

PyInstaller --onedir 佈局說明：打包進來的資料位於 sys._MEIPASS
（即 _internal/），但我們希望 sites/ 與 plugins/ 攤在 exe 旁邊供使用者編輯，
因此首次啟動時把打包內的預設「種」到 exe 目錄，之後從那裡讀寫。
"""

from __future__ import annotations

import hashlib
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


# v27 以前放的內建檔案的指紋。那時沒有記在 _installed.json，要靠這張表認出「使用者沒動過」。
# v28 起會自己記，這張表不用再加。
_OLD_BUILTIN = {
    "dm5.py": {"4a26d3af96fe5ddfcff499caecba6a16dce79050b6cd1eaf0850f3a779c674c0",   # v6-v8
               "4b7ecefddaebc0f47a1169ecdc5743563edd9f01783fe280527924513c5dfa22",   # v9
               "7e05311d0aab434725ae68245dd3ec4e439ec0693d6be1a21f751f1b6b4e5abb",   # v10-v13
               "4c6cf5cb40fbea66a429e91aba703b1987cdc847490c5f8c59dab2eef27f6991",   # v14-v16
               "b3d3bad2f022608f8d74e4417e7cf795a21be9d6e88197e042b15f57ee92aab7",   # v17
               "c6c07913adcac492ed8a94ca33b59db77a610ec833567bad47012eac0a328d39",   # v18-v20
               "917c091f1824613be440d439adf83b295835146e05d0ce450e132bafc52ca1be",   # v21
               "4346f8e39ed226a805e04e864d8db2431caa4688944dd3e67dc136874fde0fca",   # v22
               "0f4bdd88ed8572ce67a6b11f45f8cd5b71a6c14191727161a4df7b7598d83f45"},  # v23-v27
    "eightcomic.py": {"16914f9213abf888b72a0b1120f588cdb6a1dd0f91c803dc77e10865beef88e9",   # v14-v16
                      "58f9ce207f0a40a6827a204d6d2c564259cf36378ec26b59cd3a0a371556184c",   # v17-v20
                      "046f7582ec7bd41a47224ba725f5ad3af6f98ce0cf27a16fd1910588343f943e",   # v21
                      "6c9ef552744995e39a7ddea96de09d7eb641f367de43d0f1704198717a253261",   # v22
                      "060ae5998c4f6c788cd4a4302eb3b78c5a74ace11d2b23e2f5dc750173e29bb1"},  # v23-v27
    "copymanga.py": {"9c5657e3a4dccc15f5e161c5bc353ca7f88971b331e9987cb9e20e767124132b"},    # v23-v27
    "mangabz.py": {"46113574aa967f43708bbff254fc942d159614758dd68c61b8636383b3b74d5b"},      # v23-v27
    "8comic.yaml": {"ec1249750cf422c5640e376c1c5b5d6a735d575d27d862cd445a96f3f8e80f28"},     # v14-v27
    "dm5.yaml": {"cb7af9acba91d02197097537e8a17e0b50afb7e862f37e487f10d8b0e9f4dc3b"},        # v14-v27
    "_example.yaml": {"fcb4c902816b6a4e188d85193588ea277c7d2dc08c27d470496109da9219cf08",    # v14-v22
                      "9036032e7bc76448dd6c9e3f3a9db5cc919c701021a443921c9e142d77db2462"},   # v23-v27
    "copymanga.yaml": {"844160312bcf90b7929391920b1c9efc52474e5272d01405079100be7caaa4c0"},  # v23-v27
    "mangabz.yaml": {"1ade87876d3c6f84f7cdb3759a279641aa3677b09c8ec3699660631be75dadcd"},    # v23-v27
}


def _fingerprint(path: Path) -> str:
    """檔案內容的指紋（SHA-256）。換行一律當成 LF 來算：公開的 v20 打包時，換行符號被換成 CRLF。讀不到回空字串。"""
    try:
        return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    except OSError:
        return ""


def _read_installed(record: Path) -> dict[str, str]:
    """放過哪些內建檔案 → 放的時候的指紋。v27 以前只記檔名，指紋是空的。"""
    try:
        data = json.loads(record.read_text(encoding="utf-8"))
        return {str(k): str(v) for k, v in data.items()} if isinstance(data, dict) else dict.fromkeys(data, "")
    except (OSError, ValueError, TypeError):
        return {}                  # 沒有這個檔：當作都沒放過，缺的補齊一次


def seed_portable_data(base_dir: Path, resource_dir: Path) -> None:
    """
    首次啟動時把打包內的 sites/ 與 plugins/ 複製到 exe 旁邊（若尚未存在）。
    升級時，使用者沒改過的內建檔案換成新的，改過的一律保留。開發環境下 source==target，自動略過。
    怎麼知道有沒有改過：放的時候在 _installed.json 記下指紋，現在的檔案跟當時一樣，就是沒改過。
    v27 以前沒有記指紋，靠上面的 _OLD_BUILTIN 認；認不出來的當成改過。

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
        before = _read_installed(record)
        installed = dict(before)
        for item in source.iterdir():
            if not item.is_file():
                continue
            name, dest, new = item.name, target / item.name, _fingerprint(item)
            if not dest.exists():
                if name in installed:
                    continue            # 使用者刪掉的，不補回來
                shutil.copy2(item, dest)
            elif (now := _fingerprint(dest)) != new:
                if not now or now not in {installed.get(name)} | _OLD_BUILTIN.get(name, set()):
                    installed.setdefault(name, "")      # 使用者改過的，留著
                    continue
                try:
                    shutil.copy2(item, dest)
                except OSError:
                    continue            # 被佔住或唯讀：先用舊的，下次啟動再換
            installed[name] = new
        if installed != before:
            try:
                record.write_text(json.dumps(installed, indent=1, sort_keys=True), encoding="utf-8")
            except OSError:
                pass                    # 唯讀資料夾：沒記到只會多補一次，不影響使用


def run_headless(base_dir: Path, logger) -> int:
    """沒有視窗的那一種：AI 或指令叫起來的。這裡不能載入 gui 或 QtWidgets。"""
    from PySide6.QtCore import QCoreApplication

    from core import desktop, parser_engine
    from core.one_copy import OneCopy
    from core.spawn import tidy_linux
    from engine.headless import Headless
    desktop.join()              # AI 叫起來的常常不知道螢幕在哪裡；開視窗、跳通知都要用
    app = QCoreApplication(sys.argv)
    tidy_linux(started=True)
    only = OneCopy(base_dir)
    if not any(only.take() for _ in range(25)):     # 視窗可能剛按關閉、還在收拾，等它幾秒
        logger.info("已經有一個 MangaGet 在跑，不用再開無頭版")
        return 0
    seed_portable_data(base_dir, get_resource_dir())
    parser_engine.set_plugin_dir(base_dir / "plugins")
    engine = Headless(base_dir)
    if not engine._ai_on():
        logger.info("AI 開關沒有打開，無頭版不執行")
        return 0
    logger.info("無頭版開始")
    engine.begin()
    code = app.exec()
    if engine._engine_busy():
        logger.info("網站沒有回應，不再等待，直接結束程式")
        os._exit(code)
    return code


def take_seat(only, base_dir: Path, seconds: float = 30) -> bool:
    """拿到「只能有一個」的位子。被無頭版佔著的話請它讓位，等它收拾好。"""
    import time

    from core import mcp
    if only.take():
        return True
    if not mcp.make_way(base_dir):
        return False
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if only.take():
            return True
    return False


def main() -> int:
    from core.spawn import tidy_linux
    tidy_linux()
    if "--finish-update" in sys.argv:       # 一鍵更新：這一份是來幫忙換檔案的，沒有畫面
        from core import updater
        at = sys.argv.index(updater.ARG_FINISH)
        return updater.finish(Path(sys.argv[at + 1]), int(sys.argv[at + 2]))
    if "--mcp" in sys.argv:                 # AI 叫起來的：只傳話給正在跑的那一個，自己沒有畫面
        from core import mcp
        return mcp.run(get_base_dir())

    base_dir = get_base_dir()
    if (base_dir / "_update").is_dir():
        from core import updater
        if updater.unfinished(base_dir, sys.argv):
            return 0
    resource_dir = get_resource_dir()
    sys.path.insert(0, str(base_dir))

    # 最先初始化檔案日誌與全域例外攔截，確保之後任何錯誤都留得下證據
    from core import moving
    from core.applog import init_logging, install_qt_message_handler
    moving.rename_logs(base_dir)
    logger = init_logging(base_dir)
    install_qt_message_handler()   # Qt 自己的警告也寫進 log（windowed 模式沒有主控台）
    from core import mcp
    if mcp.quietly(base_dir, sys.argv):
        return run_headless(base_dir, logger)

    from PySide6.QtWidgets import QApplication

    from gui import theme
    from gui.main_window import MainWindow

    app = QApplication(sys.argv)
    tidy_linux(started=True)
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
    if not take_seat(only, base_dir):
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
    window.after_start("--after-update" in sys.argv)
    try:
        code = app.exec()
    except Exception:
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
