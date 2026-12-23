"""
minijs.py — 迷你 JavaScript 直譯器（純 Python，只支援一小部分語法）

有些站（如 8comic）的圖片網址由頁面上一段 JS 算出來，變數名稱與順序每次都隨機打亂。
用正則去猜很脆弱；直接「照著執行」就不受改名影響。需要的語法很少，因此自己實作，
不必打包 JS 引擎：沒有新相依、沒有原生程式碼當機的風險，而且這段 JS 完全碰不到
檔案與網路（只看得到呼叫端明確給的函式）。

遇到不支援的語法一律丟 JsError，並有步數上限，不會默默算錯或卡死。
"""

from __future__ import annotations

import re
from urllib.parse import unquote

from .i18n import tr


class JsError(Exception):
    pass


class _Undefined:
    def __repr__(self):
        return "undefined"

    def __bool__(self):
        return False


undefined = _Undefined()

_TOKEN = re.compile(r"""
    (?P<ws>\s+|//[^\n]*|/\*[\s\S]*?\*/)
  | (?P<num>0[xX][0-9a-fA-F]+|\d+(?:\.\d+)?)
  | (?P<str>"(?:\\[\s\S]|[^"\\])*"|'(?:\\[\s\S]|[^'\\])*')
  | (?P<id>[A-Za-z_$][\w$]*)
  | (?P<op>===|!==|\+\+|--|==|!=|<=|>=|&&|\|\||\+=|-=|\*=|/=|%=|[-+*/%=<>!?:;,.(){}\[\]])
""", re.VERBOSE)
_REGEX = re.compile(r"/((?:\\.|\[(?:\\.|[^\]\\])*\]|[^/\\\n\[])+)/([gim]*)")
_ESC = {"n": "\n", "t": "\t", "r": "\r", "b": "\b", "f": "\f", "v": "\v", "0": "\0", "\n": ""}
_KEYWORDS = {"var", "let", "const", "function", "if", "else", "for", "while", "do", "return", "break",
             "continue", "new", "typeof", "true", "false", "null", "undefined"}


def _unquote_str(raw: str) -> str:
    def rep(m):
        s = m.group(1)
        return chr(int(s[1:], 16)) if s[0] in "xu" and len(s) > 1 else _ESC.get(s, s)
    return re.sub(r"\\(x[0-9a-fA-F]{2}|u[0-9a-fA-F]{4}|[\s\S])", rep, raw[1:-1])


def _tokenize(src: str) -> list[tuple]:
    out: list[tuple] = []
    i = 0
    while i < len(src):
        # 斜線是除法還是正則，看前一個 token 是不是「值」
        if src[i] == "/" and src[i + 1:i + 2] not in ("/", "*"):
            prev = out[-1] if out else ("op", "(")
            is_value = prev[0] in ("num", "str", "id", "re") or prev[1] in (")", "]", "}")
            if not is_value and (m := _REGEX.match(src, i)):
                out.append(("re", (m.group(1), m.group(2))))
                i = m.end()
                continue
        m = _TOKEN.match(src, i)
        if not m:
            raise JsError(tr("不認得的字元 {text}", text=repr(src[i:i + 20])))
        i = m.end()
        kind, text = m.lastgroup, m.group()
        if kind == "ws":
            continue
        if kind == "num":
            out.append(("num", int(text, 16) if text[:2] in ("0x", "0X") else float(text) if "." in text else int(text)))
        elif kind == "str":
            out.append(("str", _unquote_str(text)))
        elif kind == "id" and text in _KEYWORDS:
            out.append(("kw", text))
        else:
            out.append((kind, text))
    out.append(("end", ""))
    return out


# ---------- 語法分析：產生 (節點種類, ...) 的 tuple ----------
_BINARY = [("||",), ("&&",), ("==", "!=", "===", "!=="), ("<", ">", "<=", ">="), ("+", "-"), ("*", "/", "%")]


class _Parser:
    def __init__(self, src: str):
        self.t, self.i = _tokenize(src), 0

    def peek(self, text: str) -> bool:
        k, v = self.t[self.i]
        return k in ("op", "kw") and v == text

    def take(self, text: str) -> bool:
        if self.peek(text):
            self.i += 1
            return True
        return False

    def need(self, text: str) -> None:
        if not self.take(text):
            raise JsError(tr("語法錯誤：預期 {want}，遇到 {got}", want=repr(text), got=repr(self.t[self.i][1])))

    def ident(self) -> str:
        k, v = self.t[self.i]
        if k != "id":
            raise JsError(tr("語法錯誤：預期名稱，遇到 {got}", got=repr(v)))
        self.i += 1
        return v

    def program(self) -> list:
        body = []
        while self.t[self.i][0] != "end":
            body.append(self.stmt())
        return body

    def block(self) -> list:
        body = []
        while not self.take("}"):
            if self.t[self.i][0] == "end":
                raise JsError(tr("語法錯誤：缺少 }"))
            body.append(self.stmt())
        return body

    def stmt(self):
        if self.take(";"):
            return ("block", [])
        if self.take("{"):
            return ("block", self.block())
        if self.peek("var") or self.peek("let") or self.peek("const"):
            node = self.var()
            self.take(";")
            return node
        if self.take("function"):
            name = self.ident()
            return ("func", name, *self.func_rest())
        if self.take("if"):
            self.need("(")
            cond = self.expr()
            self.need(")")
            yes = self.stmt()
            return ("if", cond, yes, self.stmt() if self.take("else") else None)
        if self.take("while"):
            self.need("(")
            cond = self.expr()
            self.need(")")
            return ("for", None, cond, None, self.stmt())
        if self.take("do"):
            body = self.stmt()
            self.need("while")
            self.need("(")
            cond = self.expr()
            self.need(")")
            self.take(";")
            return ("do", body, cond)
        if self.take("for"):
            self.need("(")
            init = None if self.peek(";") else self.var() if self.peek("var") or self.peek("let") else ("expr", self.expr())
            self.need(";")
            cond = None if self.peek(";") else self.expr()
            self.need(";")
            step = None if self.peek(")") else self.expr()
            self.need(")")
            return ("for", init, cond, step, self.stmt())
        if self.take("return"):
            val = None if self.peek(";") or self.peek("}") else self.expr()
            self.take(";")
            return ("return", val)
        for word in ("break", "continue"):
            if self.take(word):
                self.take(";")
                return (word,)
        node = ("expr", self.expr())
        self.take(";")
        return node

    def var(self):
        self.i += 1
        items = []
        while True:
            name = self.ident()
            items.append((name, self.assign() if self.take("=") else None))
            if not self.take(","):
                return ("var", items)

    def func_rest(self):
        self.need("(")
        params = []
        while not self.take(")"):
            params.append(self.ident())
            self.take(",")
        self.need("{")
        return params, self.block()

    def expr(self):
        node = self.assign()
        while self.take(","):
            node = ("comma", node, self.assign())
        return node

    def assign(self):
        left = self.ternary()
        for op in ("=", "+=", "-=", "*=", "/=", "%="):
            if self.take(op):
                if left[0] not in ("name", "member"):
                    raise JsError(tr("語法錯誤：無法指派"))
                return ("assign", op[:-1], left, self.assign())
        return left

    def ternary(self):
        cond = self.binary(0)
        if self.take("?"):
            yes = self.assign()
            self.need(":")
            return ("cond", cond, yes, self.assign())
        return cond

    def binary(self, level: int):
        if level == len(_BINARY):
            return self.unary()
        node = self.binary(level + 1)
        while True:
            for op in _BINARY[level]:
                if self.take(op):
                    node = ("bin", op, node, self.binary(level + 1))
                    break
            else:
                return node

    def unary(self):
        for op in ("!", "-", "+", "typeof"):
            if self.take(op):
                return ("unary", op, self.unary())
        for op in ("++", "--"):
            if self.take(op):
                return ("update", op, self.unary(), True)
        node = self.postfix()
        for op in ("++", "--"):
            if self.take(op):
                return ("update", op, node, False)
        return node

    def postfix(self):
        is_new = self.take("new")
        node = self.primary()
        while True:
            if self.take("."):
                k, v = self.t[self.i]
                if k not in ("id", "kw"):
                    raise JsError(tr("語法錯誤：屬性名稱"))
                self.i += 1
                node = ("member", node, ("lit", v))
            elif self.take("["):
                node = ("member", node, self.expr())
                self.need("]")
            elif self.take("("):
                args = []
                while not self.take(")"):
                    args.append(self.assign())
                    self.take(",")
                node = ("call", node, args)
                is_new = False
            else:
                return ("call", node, []) if is_new else node

    def primary(self):
        kind, v = self.t[self.i]
        self.i += 1
        if kind in ("num", "str"):
            return ("lit", v)
        if kind == "id":
            return ("name", v)
        if kind == "re":
            return ("lit", re.compile(v[0], re.IGNORECASE if "i" in v[1] else 0))
        if kind == "kw":
            if v == "function":
                if self.t[self.i][0] == "id":
                    self.i += 1
                return ("lambda", *self.func_rest())
            consts = {"true": True, "false": False, "null": None, "undefined": undefined}
            if v in consts:
                return ("lit", consts[v])
        if v == "(":
            node = self.expr()
            self.need(")")
            return node
        if v == "[":
            items = []
            while not self.take("]"):
                items.append(self.assign())
                self.take(",")
            return ("array", items)
        raise JsError(tr("不支援的語法：{got}", got=repr(v)))


# ---------- 執行 ----------
class _Break(Exception):
    pass


class _Continue(Exception):
    pass


class _Return(Exception):
    def __init__(self, value):
        self.value = value


def to_str(v) -> str:
    if isinstance(v, str):
        return v
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, float):
        if v != v:
            return "NaN"
        return str(int(v)) if v.is_integer() else repr(v)
    if isinstance(v, list):
        return ",".join("" if x is None or x is undefined else to_str(x) for x in v)
    return str(v)


def to_num(v):
    if isinstance(v, bool) or v is None:
        return int(bool(v))
    if isinstance(v, (int, float)):
        return v
    if isinstance(v, str):
        s = v.strip()
        try:
            return int(s) if s else 0
        except ValueError:
            try:
                return float(s)
            except ValueError:
                return float("nan")
    return float("nan")


def _int(v, default=0) -> int:
    n = default if v is undefined else to_num(v)
    return default if n != n else int(n)


def _loose_eq(a, b) -> bool:
    if a is None or a is undefined or b is None or b is undefined:
        return (a is None or a is undefined) and (b is None or b is undefined)
    if isinstance(a, str) and isinstance(b, str):
        return a == b
    if isinstance(a, list) or isinstance(b, list):
        return a is b if isinstance(a, list) and isinstance(b, list) else to_str(a) == to_str(b)
    return to_num(a) == to_num(b)


def js_parse_int(v=undefined, base=undefined):
    b = _int(base, 10) or 10
    digits = "0123456789abcdefghijklmnopqrstuvwxyz"[:b]
    m = re.match(rf"\s*([-+]?)([{digits}]+)", to_str(v), re.IGNORECASE)
    return int(m.group(1) + m.group(2), b) if m else float("nan")


def js_unescape(v=undefined) -> str:
    s = re.sub(r"%u([0-9a-fA-F]{4})", lambda m: chr(int(m.group(1), 16)), to_str(v))
    return unquote(s, encoding="latin-1")


_BUILTINS = {
    "String": lambda v="": to_str(v), "Number": lambda v=0: to_num(v),
    "parseInt": js_parse_int, "unescape": js_unescape, "NaN": float("nan"),
}


class _Env(dict):
    def __init__(self, parent=None):
        super().__init__()
        self.parent = parent

    def find(self, name):
        env = self
        while env is not None:
            if name in env:
                return env
            env = env.parent
        return None


class Interpreter:
    """
    host：開放給 JS 使用的函式與值。同名的 JS 函式宣告不會蓋掉 host，
    所以可以用自己的版本取代頁面上依賴瀏覽器的函式。
    """

    def __init__(self, host: dict | None = None, max_steps: int = 3_000_000):
        self.host = set(host or ())
        self.globals = _Env()
        self.globals.update(_BUILTINS)
        self.globals.update(host or {})
        self.steps = max_steps

    def run(self, source: str) -> dict:
        """執行整段程式，回傳全域變數。"""
        try:
            self._body(_Parser(source).program(), self.globals)
        except (_Break, _Continue, _Return):
            pass
        except RecursionError:
            raise JsError(tr("巢狀太深")) from None
        return self.globals

    # --- 敘述 ---
    def _body(self, body: list, env: _Env) -> None:
        for node in body:                       # 函式宣告會提升到最前面
            if node[0] == "func" and not (env is self.globals and node[1] in self.host):
                env[node[1]] = self._closure(node[2], node[3], env)
        for node in body:
            self._stmt(node, env)

    def _stmt(self, n, env) -> None:
        self.steps -= 1
        if self.steps < 0:
            raise JsError(tr("執行步數超過上限"))
        kind = n[0]
        if kind == "expr":
            self._eval(n[1], env)
        elif kind == "var":
            for name, init in n[1]:
                if init is not None:
                    env[name] = self._eval(init, env)
                else:
                    env.setdefault(name, undefined)
        elif kind == "block":
            self._body(n[1], env)
        elif kind == "if":
            if self._truthy(self._eval(n[1], env)):
                self._stmt(n[2], env)
            elif n[3]:
                self._stmt(n[3], env)
        elif kind == "for":
            if n[1]:
                self._stmt(n[1], env)
            while n[2] is None or self._truthy(self._eval(n[2], env)):
                try:
                    self._stmt(n[4], env)
                except _Break:
                    break
                except _Continue:
                    pass
                if n[3]:
                    self._eval(n[3], env)
        elif kind == "do":
            while True:
                try:
                    self._stmt(n[1], env)
                except _Break:
                    break
                except _Continue:
                    pass
                if not self._truthy(self._eval(n[2], env)):
                    break
        elif kind == "return":
            raise _Return(undefined if n[1] is None else self._eval(n[1], env))
        elif kind == "break":
            raise _Break
        elif kind == "continue":
            raise _Continue

    def _closure(self, params, body, env):
        def call(*args):
            local = _Env(env)
            for i, p in enumerate(params):
                local[p] = args[i] if i < len(args) else undefined
            try:
                self._body(body, local)
            except _Return as r:
                return r.value
            return undefined
        return call

    # --- 運算式 ---
    @staticmethod
    def _truthy(v) -> bool:
        return True if isinstance(v, list) else bool(v) and v == v

    def _eval(self, n, env):
        self.steps -= 1
        if self.steps < 0:
            raise JsError(tr("執行步數超過上限"))
        kind = n[0]
        if kind == "lit":
            return n[1]
        if kind == "name":
            scope = env.find(n[1])
            if scope is None:
                raise JsError(tr("未定義的名稱：{name}", name=n[1]))
            return scope[n[1]]
        if kind == "bin":
            return self._binary(n, env)
        if kind == "call":
            return self._call(n, env)
        if kind == "member":
            return self._get(self._eval(n[1], env), self._eval(n[2], env))
        if kind == "assign":
            value = self._eval(n[3], env)
            if n[1]:
                value = self._arith(n[1], self._eval(n[2], env), value)
            return self._set(n[2], value, env)
        if kind == "update":
            old = to_num(self._eval(n[2], env))
            new = old + (1 if n[1] == "++" else -1)
            self._set(n[2], new, env)
            return new if n[3] else old
        if kind == "cond":
            return self._eval(n[2] if self._truthy(self._eval(n[1], env)) else n[3], env)
        if kind == "unary":
            if n[1] == "typeof":
                return self._typeof(n[2], env)
            v = self._eval(n[2], env)
            return not self._truthy(v) if n[1] == "!" else -to_num(v) if n[1] == "-" else to_num(v)
        if kind == "comma":
            self._eval(n[1], env)
            return self._eval(n[2], env)
        if kind == "array":
            return [self._eval(x, env) for x in n[1]]
        if kind == "lambda":
            return self._closure(n[1], n[2], env)
        raise JsError(tr("不支援的運算：{name}", name=kind))

    def _typeof(self, n, env) -> str:
        if n[0] == "name" and env.find(n[1]) is None:
            return "undefined"
        v = self._eval(n, env)
        if v is undefined:
            return "undefined"
        if isinstance(v, bool):
            return "boolean"
        return ("string" if isinstance(v, str) else "number" if isinstance(v, (int, float))
                else "function" if callable(v) else "object")

    def _set(self, target, value, env):
        if target[0] == "name":
            (env.find(target[1]) or self.globals)[target[1]] = value
            return value
        obj, key = self._eval(target[1], env), self._eval(target[2], env)
        if isinstance(obj, list) and isinstance(key, int) and 0 <= key <= len(obj):
            obj[key:key + 1] = [value]
            return value
        raise JsError(tr("不支援的指派目標"))

    def _binary(self, n, env):
        op = n[1]
        a = self._eval(n[2], env)
        if op == "||":
            return a if self._truthy(a) else self._eval(n[3], env)
        if op == "&&":
            return self._eval(n[3], env) if self._truthy(a) else a
        b = self._eval(n[3], env)
        if op in ("==", "!="):
            return _loose_eq(a, b) == (op == "==")
        if op in ("===", "!=="):
            same = _loose_eq(a, b) and (type(a) is type(b) or {type(a), type(b)} == {int, float})
            return same == (op == "===")
        if op in ("<", ">", "<=", ">="):
            if not (isinstance(a, str) and isinstance(b, str)):
                a, b = to_num(a), to_num(b)
            return a < b if op == "<" else a > b if op == ">" else a <= b if op == "<=" else a >= b
        return self._arith(op, a, b)

    @staticmethod
    def _arith(op, a, b):
        if op == "+" and (isinstance(a, (str, list)) or isinstance(b, (str, list))):
            return to_str(a) + to_str(b)
        a, b = to_num(a), to_num(b)
        if op == "+":
            return a + b
        if op == "-":
            return a - b
        if op == "*":
            return a * b
        if b == 0 or a != a or b != b:
            return float("nan") if op == "%" or a == 0 or a != a or b != b else float("inf") * (1 if a > 0 else -1)
        if op == "/":
            r = a / b
            return int(r) if r.is_integer() else r
        r = abs(a) % abs(b)                     # JS 的餘數符號跟著被除數
        return -r if a < 0 else r

    def _call(self, n, env):
        target = n[1]
        args = [self._eval(a, env) for a in n[2]]
        if target[0] == "member":
            obj = self._eval(target[1], env)
            name = self._eval(target[2], env)
            return self._method(obj, name, args)
        fn = self._eval(target, env)
        if not callable(fn):
            raise JsError(tr("不是函式：{name}", name=target[1] if target[0] == "name" else "?"))
        return fn(*args)

    @staticmethod
    def _get(obj, key):
        if isinstance(obj, (str, list)):
            if key == "length":
                return len(obj)
            i = to_num(key)
            if i == i and int(i) == i:
                return obj[int(i)] if 0 <= i < len(obj) else undefined
        if isinstance(obj, dict) and key in obj:
            return obj[key]
        if obj is None or obj is undefined:
            raise JsError(tr("無法讀取 {owner} 的屬性 {name}", owner=to_str(obj), name=key))
        return undefined

    def _method(self, obj, name, args):
        if isinstance(obj, dict) and callable(obj.get(name)):
            return obj[name](*args)
        a = args[0] if args else undefined
        b = args[1] if len(args) > 1 else undefined
        if name == "toString":
            return to_str(obj)
        if isinstance(obj, list):
            if name == "join":
                return ("," if a is undefined else to_str(a)).join(to_str(x) for x in obj)
            if name == "push":
                obj.extend(args)
                return len(obj)
        if isinstance(obj, str):
            size = len(obj)
            if name == "substring":
                s, e = (max(0, min(size, v)) for v in (_int(a), _int(b, size)))
                return obj[min(s, e):max(s, e)]
            if name == "substr":
                s = _int(a)
                s = max(0, size + s) if s < 0 else s
                return obj[s:] if b is undefined else obj[s:s + max(0, _int(b))]
            if name == "slice":
                return obj[_int(a):_int(b, size)]
            if name == "charAt":
                i = _int(a)
                return obj[i] if 0 <= i < size else ""
            if name == "charCodeAt":
                i = _int(a)
                return ord(obj[i]) if 0 <= i < size else float("nan")
            if name == "indexOf":
                return obj.find(to_str(a), max(0, _int(b)))
            if name == "lastIndexOf":
                return obj.rfind(to_str(a))
            if name == "split":
                if a is undefined:
                    return [obj]
                return list(obj) if a == "" else obj.split(to_str(a))
            if name in ("toLowerCase", "toUpperCase"):
                return obj.lower() if name == "toLowerCase" else obj.upper()
            if name == "match" and isinstance(a, re.Pattern):
                m = a.search(obj)
                return [m.group(), *(undefined if g is None else g for g in m.groups())] if m else None
            if name == "replace" and isinstance(a, str) and isinstance(b, str):
                return obj.replace(a, b, 1)
        raise JsError(tr("不支援的方法：{name}", name=name))
