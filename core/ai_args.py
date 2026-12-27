"""
ai_args.py — AI 給的參數對不對：照工具清單（core/ai_tools.py）寫的檢查，不對就不做

以前看不懂的參數是直接略過。這很危險：AI 說「刪第 3 話」，刪除檔案沒有 chapters 這個參數，略過以後就變成刪整部；
ids 打成 id，略過以後就變成整個書架。所以多給的、少給的、寫錯的一律不做，並告訴 AI 哪裡不對。

null 當成沒給：有的 AI 程式會把沒用到的參數都填 null。
只認清單裡真的用到的那幾種規則；清單用了這裡不認得的，tests/test_ai.py 的 ArgsTest 會失敗。
"""

from __future__ import annotations

import difflib

from .ai_tools import TOOLS

SCHEMAS = {t["name"]: t["inputSchema"] for t in TOOLS}
KINDS = {"string": (str, "text"), "integer": (int, "a whole number"), "number": ((int, float), "a number"),
         "boolean": (bool, "true or false"), "array": (list, "a list"), "object": (dict, "an object")}
RULES = {"type", "description", "default", "enum", "minimum", "maximum", "items", "minItems", "maxItems", "properties", "required",
         "additionalProperties"}
SOME = 5            # 最多說幾個，不然亂給一百個就回一大篇


def given(args: dict) -> dict:
    return {k: given(v) if isinstance(v, dict) else v for k, v in args.items() if v is not None}


def plain(text, most: int = 40) -> str:
    """AI 或 AI 程式給的字，要寫進日誌：一行、沒有看不見的字、不能太長。"""
    return " ".join("".join(c if c.isprintable() else " " for c in str(text or "")).split())[:most]


def _name(text) -> str:
    return f'"{plain(text)}"'


def _object(value: dict, rule: dict, where: str) -> list[str]:
    props, need = rule.get("properties", {}), rule.get("required", [])
    bad = []
    for key in value:
        if key not in props:
            near = difflib.get_close_matches(str(key), [k for k in props if k not in value], 1, 0.6)
            bad.append(f"{where} has no {_name(key)}" + (f" (did you mean {near[0]}?)" if near else ""))
    bad += [f"{where} needs {key}" for key in need if key not in value]
    for key, sub in props.items():
        if key in value:
            bad += _value(value[key], sub, key)
    return bad


def _value(value, rule: dict, where: str) -> list[str]:
    cls, words = KINDS[rule["type"]]
    if not isinstance(value, cls) or (isinstance(value, bool) and rule["type"] != "boolean"):
        return [f"{where} must be {words}"]
    if "enum" in rule and value not in rule["enum"]:
        return [f"{where} must be one of: {', '.join(rule['enum'])}"]
    if "minimum" in rule and not value >= rule["minimum"]:
        return [f"{where} must be at least {rule['minimum']}"]
    if "maximum" in rule and not value <= rule["maximum"]:
        return [f"{where} must be at most {rule['maximum']}"]
    if isinstance(value, dict):
        return _object(value, rule, where)
    if isinstance(value, list):
        if len(value) < rule.get("minItems", 0):
            return [f"{where} is empty. Leave it out if it is not needed"]
        if len(value) > rule.get("maxItems", float("inf")):
            return [f"{where} can have at most {rule['maxItems']} items at a time"]
        return next((bad for x in value if (bad := _value(x, rule["items"], f"each item in {where}"))), [])
    return []


def wrong(tool: str, args: dict) -> str:
    """哪裡不對，給 AI 看的一段話；都對就回空的。"""
    rule = SCHEMAS[tool]
    bad = _object(args, rule, tool)
    if not bad:
        return ""
    takes = ", ".join(k + (" (required)" if k in rule["required"] else "") for k in rule["properties"]) or "nothing"
    return (f"Nothing was done. {'; '.join(bad[:SOME])}. {tool} takes: {takes}. If this tool cannot do exactly what the user asked, "
            "tell them so. Do not call it again with that part left out unless they agree.")
