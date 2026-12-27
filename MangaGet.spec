# -*- mode: python ; coding: utf-8 -*-
"""
MangaGet.spec — 建置設定（Spec 驅動）

動態 plugin 的 hiddenimports 在此於「建置期」掃描產生，
main.py 不再需要任何 import 錨點（建置期關注點回歸建置設定檔）。

設計要點：
1. 所有路徑以 SPECPATH 錨定 —— glob 若用相對路徑，換個目錄執行
   PyInstaller 就會無聲掃到 0 個 plugin，打出「看似成功、實則缺件」的包。
2. 掃描結果印到建置 log —— 打包缺 plugin 相依是「使用者執行期才爆炸」
   的延遲性錯誤，必須在建置期就看得見打進了什麼。
3. 沿用 sites/ 的底線約定：_ 開頭的 .py（模板/暫存）不打包。
"""

import re
from pathlib import Path

from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo, VarStruct, VSVersionInfo)

# SPECPATH 是 PyInstaller 注入的全域變數：本 spec 檔所在目錄的絕對路徑。
ROOT = Path(SPECPATH)  # noqa: F821 — PyInstaller 執行期注入

plugin_dir = ROOT / "plugins"
dynamic_plugins = sorted(
    f"plugins.{p.stem}"
    for p in plugin_dir.glob("*.py")
    if not p.stem.startswith("_")          # 底線開頭不打包（同 sites/ 約定）
)

# core.* 其實都被 main.py / gui 靜態 import 覆蓋，此清單技術上冗餘。
# 保留是「契約宣告」：外部熱插 plugin 依賴 `from core.xxx import ...`，
# 這裡明文保證 core 全模組一定在包內，不受未來 gui 端 import 重構影響。
core_imports = [
    "core.aes",
    "core.ai_apps",
    "core.ai_desk",
    "core.ai_port",
    "core.ai_tools",
    "core.applog",
    "core.by_name",
    "core.cbz",
    "core.chapter_store",
    "core.chapters",
    "core.cli",
    "core.download_manager",
    "core.hanzi",
    "core.hanzi_data",
    "core.http_gateway",
    "core.i18n",
    "core.image_check",
    "core.intros",
    "core.json_store",
    "core.lang_en",
    "core.lanes",
    "core.lzstring",
    "core.mcp",
    "core.minijs",
    "core.moving",
    "core.notify",
    "core.one_copy",
    "core.packed",
    "core.parser_engine",
    "core.safe_json",
    "core.search",
    "core.shelf",
    "core.site_registry",
    "core.spawn",
    "core.planner",
    "core.sources",
    "core.task_store",
    "core.trash",
    "core.updater",
    "core.updates",
    "core.verify",
    "core.version",
    "engine.headless",
]

all_hidden_imports = core_imports + dynamic_plugins

print("=" * 60)
print(f"[MangaGet.spec] 掃描到 {len(dynamic_plugins)} 個 plugin: {dynamic_plugins}")
print("=" * 60)
if not dynamic_plugins:
    # fail-loud：plugins/ 空掃通常代表路徑錨定壞了，而不是真的沒有 plugin。
    raise SystemExit(
        f"[MangaGet.spec] 錯誤：{plugin_dir} 下掃不到任何 plugin。"
        "若這不是預期行為，請檢查 spec 是否被移動或目錄結構是否變更。"
    )

# ---- 瘦身（v20）：PyInstaller 會把「可能有關」的都收進來，這裡拿掉確定用不到的 ----
# 別的套件「有裝就順便用」的選用相依。網頁一律用 html.parser 解析，連線用 Python 內建的 ssl。
UNUSED_MODULES = ["lxml", "cryptography", "OpenSSL", "cffi", "pycparser", "setuptools", "pkg_resources", "tkinter",
                  "PySide6.QtNetwork"]
# 只用到 QtCore、QtGui、QtWidgets、QtSvg。3D、QML、PDF、虛擬鍵盤和 Qt 自己的網路功能都沒用到
UNUSED_LIBS = ("opengl32sw", "d3dcompiler", "qt6quick", "qt6qml", "qt6pdf", "qt6opengl", "qt6network", "qtnetwork",
               "qt6virtualkeyboard", "libcrypto-3-x64", "libssl-3-x64", "qdirect2d", "qtiff", "qpdf")
UNUSED_PLUGINS = ("tls", "networkinformation", "generic", "platforminputcontexts")


def unused_file(dest: str) -> bool:
    parts = dest.replace("\\", "/").lower().split("/")
    if parts[-1].startswith(UNUSED_LIBS):
        return True
    if "plugins" in parts and parts[-2] in UNUSED_PLUGINS:
        return True
    return parts[-1].endswith(".qm") and parts[-1] not in ("qtbase_zh_tw.qm", "qtbase_zh_cn.qm")      # Qt 自己的文字只需要中文，英文內建


a = Analysis(
    [str(ROOT / "main.py")],
    pathex=[str(ROOT)],
    binaries=[],
    # datas 是「攤在 exe 旁、供使用者編輯」的種子副本（見 main.seed_portable_data）；
    # hiddenimports 則把同一批 .py 編進 PYZ 供 fallback import。兩者用途不同、並存。
    datas=[
        (str(ROOT / "sites"), "sites"),
        (str(ROOT / "plugins"), "plugins"),
        (str(ROOT / "assets" / "tick-light.png"), "assets"),
        (str(ROOT / "assets" / "tick-dark.png"), "assets"),
    ],
    hiddenimports=all_hidden_imports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=UNUSED_MODULES,
    noarchive=False,
    optimize=0,
)
before = len(a.binaries) + len(a.datas)
a.binaries = [x for x in a.binaries if not unused_file(x[0])]
a.datas = [x for x in a.datas if not unused_file(x[0])]
print(f"[MangaGet.spec] 拿掉 {before - len(a.binaries) - len(a.datas)} 個用不到的檔案")
pyz = PYZ(a.pure)

VERSION = int(re.search(r"^VERSION = (\d+)", (ROOT / "core" / "__init__.py").read_text(encoding="utf-8"), re.MULTILINE).group(1))


def about(name: str, what: str) -> VSVersionInfo:
    """按右鍵 → 內容看得到的名稱和版本。工作管理員、防毒和防火牆的視窗也用 FileDescription 稱呼這個程式。"""
    number = (VERSION, 0, 0, 0)
    words = {"CompanyName": "Gregory", "FileDescription": what, "FileVersion": f"{VERSION}.0.0.0", "InternalName": name,
             "LegalCopyright": "Copyright (c) 2026 Gregory. MIT License.", "OriginalFilename": f"{name}.exe",
             "ProductName": "MangaGet", "ProductVersion": f"{VERSION}.0.0.0"}
    return VSVersionInfo(
        ffi=FixedFileInfo(filevers=number, prodvers=number),
        kids=[StringFileInfo([StringTable("040904B0", [StringStruct(k, v) for k, v in words.items()])]),
              VarFileInfo([VarStruct("Translation", [0x0409, 0x04B0])])])


# 指令版：只傳話，不需要 Qt。跟視窗版放在同一個資料夾，共用 _internal/
b = Analysis(
    [str(ROOT / "cli.py")], pathex=[str(ROOT)], binaries=[], datas=[], hiddenimports=[], hookspath=[], runtime_hooks=[],
    excludes=[*UNUSED_MODULES, "PySide6", "shiboken6", "requests", "bs4", "gui", "engine", "plugins"], noarchive=False, optimize=0,
)
cli_exe = EXE(
    PYZ(b.pure), b.scripts, [], exclude_binaries=True, name="mangaget-cli", debug=False, strip=False, upx=False,
    console=True,    # 在終端機裡要看得到輸出，所以另外一支
    icon=str(ROOT / "assets" / "icon.ico"),
    version=about("mangaget-cli", "MangaGet command line"),
)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="MangaGet",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,   # 不用 UPX：加殼是防毒啟發式誤判的高風險特徵，且 --onedir 沒有體積壓力
    console=False,   # 等同 --windowed
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ROOT / "assets" / "icon.ico"),
    version=about("MangaGet", "MangaGet"),
)
have = {x[0] for x in a.binaries}
coll = COLLECT(
    exe,
    cli_exe,
    a.binaries,
    [x for x in b.binaries if x[0] not in have and not unused_file(x[0])],
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="MangaGet",
)
