"""
ai_fit.py — 給 AI 的回答不能太長：放不下就從清單後面一筆一筆拿掉，並說拿掉幾個、怎麼看剩下的

AI 程式收到太長的回答會自己切掉後面，AI 不知道少了什麼，就把看到的當成全部。所以由我們來縮：
只拿掉整筆，不切文字，回答永遠是完整的 JSON；提醒、總數、next 這些不在清單裡的都不動。
任務（tasks）最多只縮成編號，不會不見：下載已經開始了，沒有編號就再也問不到進度。
失敗的（FAILED）最後才拿：AI 要告訴使用者的就是這些。
已經做了的事，不能說「少問一點」：AI 會以為沒做成，再送一次。
只有 MCP 用，由主程式做（core/ai_port.py）：更新之後，還沒重開的 AI 也用得到新的。主程式比較舊時，才由 core/mcp.py 做。
指令版 mangaget-cli 是給人和程式讀的，要完整的。
"""

from __future__ import annotations

import copy
import json

from .ai_tools import TOOLS

LIMIT = 20_000          # 幾個字。常見的 AI 程式大約 25,000 個 token 就會切，中文一個字可能就是一個多
KEEP = "tasks"
FAILED = frozenset({"failed", "problems"})
_CHANGES = frozenset(t["name"] for t in TOOLS if not t["annotations"]["readOnlyHint"])
_LOOKS = ("list", "result")             # 會改東西的工具裡，只是看看的 action


def size(value) -> int:
    return len(json.dumps(value, ensure_ascii=False))


def _lists(value, path: tuple = ()):
    """回答裡所有不只一筆的清單：(在哪裡, 放它的那一層, 名稱)。"""
    if isinstance(value, dict):
        for k, v in value.items():
            if isinstance(v, list) and len(v) > 1 and k != KEEP:
                yield (*path, k), value, k
            yield from _lists(v, (*path, k))
    elif isinstance(value, list):
        for i, v in enumerate(value):
            yield from _lists(v, (*path, i))


def fit(tool: str, args: dict, result, limit: int = LIMIT):
    """放得下就原封不動。"""
    if not isinstance(result, dict) or size(result) <= limit:
        return result
    out, room, gone = copy.deepcopy(result), limit - 600, {}         # 600：留給下面要說的話
    while size(out) > room and (found := list(_lists(out))):
        path, holder, key = max(found, key=lambda f: (f[2] not in FAILED, size(f[1][f[2]])))        # 每次都從最長的那一份拿，失敗的留到最後
        rows = holder[key]
        n = max(1, min(len(rows) - 1, (size(out) - room) * len(rows) // max(1, size(rows))))
        holder[key] = rows[:-n]
        gone[path] = gone.get(path, 0) + n
    if size(out) > room and isinstance(out.get(KEEP), list):
        out[KEEP] = [{"task": t["task"]} if isinstance(t, dict) and "task" in t else t for t in out[KEEP]]
        gone[KEEP, "details"] = len(out[KEEP])
    left = {".".join(map(str, p)): n for p, n in gone.items() if all(_there(out, p[:i + 1]) for i in range(len(p))) or p[0] == KEEP}
    out["left_out"] = dict(sorted(left.items(), key=lambda kv: -kv[1])[:8])
    if tool == "list_shelf" and ("manga",) in gone:                  # 接著看的位置要照真的給了幾部算，不然中間那幾部會被跳過
        after = int(args.get("offset") or 0) + len(out["manga"])
        out["more"] = out.get("total", after) - after
        how = f"Call list_shelf again with offset={after} for the next ones, or narrow it with text or show."
    elif tool == "get_status":
        how = "Call get_status with tasks to see particular downloads."
    elif tool == "check_request" or (tool in _CHANGES and args.get("action") not in _LOOKS):
        how = "MangaGet has already handled this call: do not send it again to see the rest. Use get_status or list_shelf to look."
    else:
        how = "Ask for less at a time, such as one manga."
    out["about_left_out"] = ("This answer was too long, so left_out says how many items were removed from the end of each list. "
                              f"{how} Tell the user the list is not complete.")
    return out


def _there(value, path: tuple) -> bool:
    for p in path:
        try:
            value = value[p]
        except (KeyError, IndexError, TypeError):
            return False
    return True
