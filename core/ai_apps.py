"""
ai_apps.py — 幫使用者把 MangaGet 接上 Claude Desktop、Antigravity、ChatGPT

它們都是在一個設定檔裡寫「要叫起哪支程式」。這裡只加上或拿掉 mangaget 這一筆，其他一個字都不動；
寫之前先把原本的檔案留一份（.bak-mangaget），寫完重讀一次，跟預期不一樣就換回去。
看不懂的設定檔不碰，請使用者自己貼。
"""

from __future__ import annotations

import json
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path

import tomllib

from .i18n import tr

NAME = "mangaget"
GUIDE = """請把 MangaGet 接到你自己身上。它是我電腦上的漫畫下載器，提供 MCP 工具。

1. 新增一個 stdio 的 MCP 伺服器，名字叫 mangaget，讓我在每個資料夾都能用：
   程式：{program}
   參數：{args}
2. 你有自己的指令就用指令，例如：
   Claude Code：claude mcp add --scope user mangaget -- {line}
   Codex：codex mcp add mangaget -- {line}
   GitHub Copilot CLI：copilot mcp add mangaget -- {line}
   Qwen Code：qwen mcp add --scope user mangaget {line}
   OpenClaw：openclaw mcp add mangaget --command {program_line} {arg_line}
   在 PowerShell 裡，中間單獨的 -- 會被吃掉，要寫成 '--'。
   沒有指令的話，把這一筆加進你的 MCP 設定檔。你的格式不是這樣的話，照你自己的格式改寫：
{json}
3. 只動 mangaget 這一筆，其他設定不要改。已經有 mangaget、但位置不一樣的話，先移除再加。
4. 讀一次設定，確認程式和參數跟上面一樣。然後告訴我要不要把你重開。
5. 重開之後，用 get_status 試一次。它說 AI 的開關沒有打開的話，請我自己到 MangaGet 的「AI」頁打開，不要去改 MangaGet 的檔案。"""
_BLOCK = re.compile(r"(?ms)^[ \t]*\[mcp_servers\.(?:mangaget|\"mangaget\"|'mangaget')(?:\.[^\]\n]*)?\][^\n]*\n?.*?(?=^[ \t]*\[|\Z)")


def command() -> list[str]:
    """AI 程式要怎麼叫起這一份 MangaGet。"""
    if getattr(sys, "frozen", False):
        return [str(Path(sys.executable)), "--mcp"]
    return [sys.executable, str(Path(__file__).resolve().parent.parent / "main.py"), "--mcp"]


class Unreadable(Exception):
    """設定檔看不懂或寫不進去，沒有動它。"""


@dataclass(frozen=True)
class App:
    key: str
    name: str
    file: Path | None           # None：這台電腦上沒看到這個程式

    @property
    def toml(self) -> bool:
        return self.file is not None and self.file.suffix == ".toml"


def _claude(home: Path, env) -> Path | None:
    """Claude Desktop 換過好幾次位置：舊的資料夾會留著，但裡面有 .user-data-left… 的就是搬走了。"""
    name = "claude_desktop_config.json"
    local, roaming = env.get("LOCALAPPDATA"), env.get("APPDATA")
    dirs: list[Path] = []
    if local:
        dirs += [*Path(local).glob("Claude-Data/claude_*"), *Path(local).glob("Packages/Claude_*/LocalCache/Roaming/Claude")]
    dirs += [Path(roaming) / "Claude"] if roaming else []
    dirs += [home / "Library/Application Support/Claude"] if sys.platform == "darwin" else []
    dirs += [Path(env.get("XDG_CONFIG_HOME") or home / ".config") / "Claude"] if sys.platform.startswith("linux") else []
    dirs = [d for d in dirs if d.is_dir() and not any(d.glob(".user-data-left*"))]
    found = [d / name for d in dirs if (d / name).is_file()]
    return max(found, key=lambda f: f.stat().st_mtime) if found else dirs[0] / name if dirs else None


def find(home: Path | None = None, env=None) -> list[App]:
    home, env = Path(home or Path.home()), os.environ if env is None else env
    gemini, codex = home / ".gemini", Path(env.get("CODEX_HOME") or home / ".codex")
    agy = any((gemini / d).is_dir() for d in ("config", "antigravity", "antigravity-ide", "antigravity-cli"))
    return [App("claude", "Claude Desktop", _claude(home, env)),
            App("antigravity", "Antigravity", gemini / "config" / "mcp_config.json" if agy else None),
            App("chatgpt", "ChatGPT", codex / "config.toml" if codex.is_dir() else None)]


def _read(app: App) -> tuple[str, dict]:
    try:
        raw = app.file.read_bytes().decode("utf-8") if app.file.exists() else ""
        text = raw.removeprefix("\ufeff")
        data = tomllib.loads(text.replace("\r\n", "\n")) if app.toml else json.loads(text) if text.strip() else {}
    except (OSError, ValueError) as exc:
        raise Unreadable(str(exc)) from exc
    servers = data.get(_top(app), {}) if isinstance(data, dict) else None
    if not isinstance(servers, dict):
        raise Unreadable(_top(app))
    return raw, data


def _top(app: App) -> str:
    return "mcp_servers" if app.toml else "mcpServers"


def state(app: App, command: list[str]) -> str:
    """"missing" 沒有這個程式／"unreadable"／"no" 還沒接／"other" 接到別的位置的 MangaGet／"here" 接好了。"""
    if app.file is None:
        return "missing"
    try:
        entry = _read(app)[1].get(_top(app), {}).get(NAME)
    except Unreadable:
        return "unreadable"
    if not isinstance(entry, dict):
        return "no"
    same = os.path.normcase(str(entry.get("command", ""))) == os.path.normcase(command[0]) and entry.get("args") == command[1:]
    return "here" if same else "other"


def entry(command: list[str]) -> dict:
    return {"command": command[0], "args": command[1:]}


def snippet(command: list[str]) -> str:
    """給其他 AI 程式自己貼的。"""
    return json.dumps({"mcpServers": {NAME: entry(command)}}, ensure_ascii=False, indent=2)


@dataclass(frozen=True)
class Form:
    """「複製設定」的一種寫法。"""
    name: str
    where: str                  # 貼到哪裡


FORMS = {
    "json": Form("一般", "貼到那個程式的 MCP 設定裡。Cherry Studio、Cursor、Windsurf、Trae、Qoder、CodeBuddy、Kimi Code、Qwen Code、Gemini CLI 都是這一種。"),
    "codex": Form("Codex", "貼到使用者資料夾裡的 .codex/config.toml 最後面。已經有 [mcp_servers.mangaget] 的話，先把舊的那一段刪掉。"),
    "dsh": Form("DeepSeek Harness", "到它的「插件」頁，打開實驗性的「連接器」，新增一個 MCP 伺服器，選本機命令，再填這三格。"),
    "vscode": Form("VS Code", "在 VS Code 按 Ctrl+Shift+P，執行「MCP: Open User Configuration」，貼到打開的檔案。"),
    "opencode": Form("OpenCode", "貼到使用者資料夾裡的 .config/opencode/opencode.json。第 1 版和第 2 版都讀得懂。"),
    "hermes": Form("Hermes", "貼到 config.yaml。Windows 在 %LOCALAPPDATA%\\hermes，其他系統在 ~/.hermes。已經有 mcp_servers 的話，只貼它底下那幾行。"),
}


def fields(kind: str, command: list[str]) -> list[tuple[str, str]]:
    """[(這一格叫什麼, 內容)]。整段貼的只有一格，沒有名稱。"""
    program, args = command[0], command[1:]
    if kind == "dsh":
        return [("名稱", NAME), ("命令", program), ("參數", "\n".join(args))]        # 參數一行一個
    if kind == "codex":
        return [("", _toml("", None, entry(command)))]
    if kind == "hermes":                        # 雙引號的 YAML 字串跟 JSON 寫法一樣，路徑裡的反斜線、空格才不會出錯
        return [("", f"mcp_servers:\n  {NAME}:\n    command: {_quoted(program)}\n    args: {_quoted(args)}\n")]
    data = {"vscode": {"servers": {NAME: {"type": "stdio"} | entry(command)}},
            "opencode": {"$schema": "https://opencode.ai/config.json", "mcp": {NAME: {"type": "local", "command": command, "enabled": True}}},
            }.get(kind)
    return [("", snippet(command) if data is None else json.dumps(data, ensure_ascii=False, indent=2))]


def _quoted(value) -> str:
    return json.dumps(value, ensure_ascii=False)


def guide(command: list[str]) -> str:
    """貼給會下指令的 AI（Claude Code、Codex…），它照著做就會自己接上。"""
    line = [f'"{c}"' if c == command[0] or " " in c else c for c in command]
    return tr(GUIDE, program=command[0], args=" ".join(command[1:]), line=" ".join(line), program_line=line[0],
              arg_line=" ".join(f"--arg={c}" for c in line[1:]), json=snippet(command))


def connect(app: App, command: list[str]) -> None:
    _change(app, entry(command))


def disconnect(app: App) -> None:
    _change(app, None)


def _change(app: App, new: dict | None) -> None:
    if app.file is None:
        raise Unreadable(app.name)
    raw, data = _read(app)
    want = json.loads(json.dumps(data)) if not app.toml else tomllib.loads(raw.removeprefix("\ufeff").replace("\r\n", "\n"))
    servers = want.setdefault(_top(app), {})
    servers.pop(NAME, None)
    if new is not None:
        servers[NAME] = new
    text = (_toml if app.toml else _json)(raw.removeprefix("\ufeff").replace("\r\n", "\n"), want, new)
    if "\r\n" in raw:
        text = text.replace("\n", "\r\n")
    old = app.file.read_bytes() if app.file.exists() else None
    try:
        app.file.parent.mkdir(parents=True, exist_ok=True)
        if old is not None:
            app.file.with_name(app.file.name + ".bak-mangaget").write_bytes(old)
        tmp = app.file.with_name(app.file.name + ".mangaget-tmp")
        tmp.write_bytes((("\ufeff" if raw.startswith("\ufeff") else "") + text).encode("utf-8"))
        os.replace(tmp, app.file)
    except OSError as exc:
        raise Unreadable(str(exc)) from exc
    try:
        got = _read(app)[1]
    except Unreadable:
        got = None
    if got is None or _bare(got, app) != _bare(want, app):
        if old is not None:
            app.file.write_bytes(old)
        raise Unreadable(app.file.name)


def _bare(data: dict, app: App) -> dict:
    """比對用：空的 mcpServers 跟沒有是一樣的。"""
    return {k: v for k, v in data.items() if not (k == _top(app) and not v)}


def _json(text: str, want: dict, _new) -> str:
    second = (text.split("\n") + [""])[1]
    indent = len(second) - len(second.lstrip(" ")) or 2
    return json.dumps(want, ensure_ascii=False, indent="\t" if second.startswith("\t") else indent) + ("\n" if text.endswith("\n") else "")


def _toml(text: str, _want, new) -> str:
    """Python 沒有內建寫 TOML 的，重寫整份也會弄丟註解，所以只動那一段文字。"""
    text = _BLOCK.sub("", text)
    if new is None:
        return text
    lines = [f"[mcp_servers.{NAME}]", f"command = {json.dumps(new['command'], ensure_ascii=False)}", f"args = {json.dumps(new['args'])}"]
    return (text.rstrip("\n") + "\n\n" if text.strip() else "") + "\n".join(lines) + "\n"
