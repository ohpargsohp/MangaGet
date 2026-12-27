"""
core/minijs.py：答案是用 Node.js 算的，不是用它自己算的。有裝 Node 的電腦會再比一次，確認這張表沒有寫錯。
做不到的語法要明白說做不到，不能給一個看起來像對的答案。
"""

import json
import math
import shutil
import subprocess
import tracemalloc
import unittest

from core.minijs import Interpreter, JsError, js_unescape, undefined

NAN, INF = float("nan"), float("inf")

VALUES = [
    # 加減乘除
    ("1+2*3-4/2", 5), ("-7%3", -1), ("7%-3", 1), ("10/4", 2.5), ("1/0", INF), ("-1/0", -INF), ("0/0", NAN), ("5%0", NAN), ("0.1+0.2", 0.30000000000000004),
    ('"a"+1', "a1"), ('1+"a"', "1a"), ('"3"*"4"', 12), ('"3"-1', 2), ('"x"-1', NAN), ("[5]*2", 10), ('[1,2]+""', "1,2"), ("10/2/5", 1),
    ("9007199254740993", 9007199254740992), ("99999999999*99999999999", 9.9999999998e21),
    # 數字變成字
    ('""+null', "null"), ('""+undefined', "undefined"), ('""+true', "true"), ('""+1.5', "1.5"), ('""+4.0/2', "2"), ('""+(1/0)', "Infinity"), ('""+(-1/0)', "-Infinity"),
    ('""+(0/0)', "NaN"), ('""+0.0000001', "1e-7"), ('""+0.00001', "0.00001"), ('""+123456789012345680000', "123456789012345680000"),
    ('""+99999999999*1', "99999999999"), ('""+(99999999999*99999999999)', "9.9999999998e+21"), ('[1,[2,3],null,undefined]+""', "1,2,3,,"),
    # 字變成數字：Python 認得、JS 不認得的要分清楚
    ('+""', 0), ('+" 12 "', 12), ('+"1e3"', 1000), ('+"0x1f"', 31), ('+"1_0"', NAN), ('+"inf"', NAN), ('+"Infinity"', INF), ("+[]", 0), ("+[7]", 7), ("+true", 1), ("+null", 0),
    ("+undefined", NAN), ('-"3"', -3), ('Number("0x10")', 16), ('Number("5",6)', 5), ("String(5,6)", "5"), ("String([1,2])", "1,2"),
    ('parseInt("12px")', 12), ('parseInt("0x1f")', 31), ('parseInt("0x1f",16)', 31), ('parseInt("1f",16)', 31), ('parseInt("101",2)', 5), ('parseInt("08")', 8), ('parseInt("-5")', -5),
    ('parseInt("3.9")', 3), ('parseInt("z")', NAN), ('parseInt("12",40)', NAN), ('parseInt("12",1)', NAN), ('parseInt("9",8)', NAN), ('parseInt("12",0)', 12),
    # 比較
    ('1=="1"', True), ('1==="1"', False), ("1===1.0", True), ("true===1", False), ("null==undefined", True), ("null===undefined", False), ("null==0", False), ('""==0', True),
    ("NaN==NaN", False), ("[1]==1", True), ("parseInt==parseInt", True), ('"10"<"9"', True), ('"10"<9', False), ("undefined<1", False), ("2>=2", True), ('"a"!=="a"', False),
    # 真假
    ("!0", True), ('!"0"', False), ("![]", False), ("!!NaN", False), ('0||"b"', "b"), ('"a"||"b"', "a"), ("0&&1", 0), ("1&&2||3", 2), ("0?1:0?2:3", 3), ("(1,2,3)", 3),
    ("typeof zzz", "undefined"), ("typeof null", "object"), ("typeof []", "object"), ("typeof parseInt", "function"), ("typeof true", "boolean"), ("typeof 1", "number"), ('typeof "a"', "string"),
    # 切字串
    ('"abcdef".substring(2)', "cdef"), ('"abcdef".substring(4,1)', "bcd"), ('"abcdef".substring(-3,2)', "ab"), ('"abcdef".substring(1/0,2)', "cdef"), ('"abcdef".substring(0/0,2)', "ab"),
    ('"abcdef".substr(-3,2)', "de"), ('"abcdef".substr(1,3)', "bcd"), ('"abcdef".substr(9)', ""), ('"abcdef".substr(1,-1)', ""), ('"abcdef".slice(1,-1)', "bcde"), ('"abcdef".slice(4,1)', ""),
    ('"abc".charAt(1)', "b"), ('"abc".charAt(9)', ""), ('"abc".charCodeAt(1)', 98), ('"abc".charCodeAt(9)', NAN), ('"abc"[1]', "b"), ('"abc"[9]', undefined), ('"abc"[-1]', undefined),
    ('"abc".length', 3), ('"abc".foo', undefined), ('"abcabc".indexOf("c",3)', 5), ('"abc".indexOf("",99)', 3), ('"abcabc".lastIndexOf("a")', 3), ('"abc".indexOf("z")', -1),
    ('"a-b-c".split("-")', ["a", "b", "c"]), ('"abc".split("")', ["a", "b", "c"]), ('"abc".split()', ["abc"]), ('"AbC".toLowerCase()', "abc"), ('"AbC".toUpperCase()', "ABC"),
    ('"12a".match(/[a-z]$/)', ["a"]), ('"12".match(/[a-z]$/)', None), ('"ABC".match(/b/i)', ["B"]), ('"ab".match(/(a)(x)?/)', ["a", "a", undefined]), (r'"a\nb".match(/^b/m)', ["b"]),
    ('"x/y".match(/[/]/)', ["/"]), ('"aXbX".replace("X","-")', "a-bX"), ("(1.5).toString()", "1.5"),
    # 陣列
    ('[1,2,3].join("-")', "1-2-3"), ('[1,null,undefined,2].join("-")', "1---2"), ("[1,2].join()", "1,2"), ("[1,2][5]", undefined), ("[1,2].push(3)", 3), ("[1,]", [1]),
    # 第幾個：要剛好寫成 0、1、12 才算，其他都只是別的名字
    *((f"[10,20][{key}]", want) for key, want in (
        ('"1"', 20), ("1.0", 20), ("[1]", 20), ("-0", 10), ("0.5", undefined), ("true", undefined), ("false", undefined), ("null", undefined), ("undefined", undefined), ('""', undefined),
        ('"01"', undefined), ('" 1"', undefined), ('"1.0"', undefined), ('"+1"', undefined), ('"-0"', undefined), ('"1e0"', undefined), ('"0x1"', undefined), ('"length"', 2))),
    *((f'"xy"[{key}]', want) for key, want in (('"1"', "y"), ("[1]", "y"), ("true", undefined), ("null", undefined), ('""', undefined), ('"01"', undefined), ('" 1"', undefined), ('"length"', 2))),
    # 寫法
    (r'"\x41\u4e2d\n\t\\\'\"\0\q"', "A中\n\t\\'\"\0q"), ('"a\\\nb"', "ab"), ("0x1F", 31), ('unescape("%41%2f%u4e2d")', "A/中"), ('unescape("%zz%4")', "%zz%4"), ('unescape("%E4")', "ä"),
    ('unescape("%2525")', "%25"), ("[1,2,3,/* 註解 */4].length", 4),
]

PROGRAMS = [
    ("for、continue、break", 'var r="";for(var i=0;i<5;i++){if(i==1)continue;if(i==4)break;r+=i}', "023"),
    ("沒有條件的 for", "var r=0;for(;;){if(++r>3)break}", 4),
    ("while", "var r=0;while(r<5)r++;", 5),
    ("do 一定先做一次", "var r=9;do{r++}while(r<3)", 10),
    ("do 裡的 break 和 continue", "var r=0;do{r++;if(r==2)continue;if(r==4)break}while(true)", 4),
    ("先加後加不一樣", "var i=5;var r=[i++,++i,i--,--i]", [5, 7, 7, 5]),
    ("else if", "var r=1;if(r==2)r=2;else if(r==1){r=7}else r=3", 7),
    ("每一種指派", "var r=1;r+=2;r-=1;r*=6;r/=4;r%=2", 1),
    ("改陣列", "var a=[1,2];var b=a;b[0]+=5;b[1]++;b[2]=4;var r=a", [6, 3, 4]),
    ("用字或小數指定第幾個", 'var a=[10,20];a["1"]=7;a[0.5*2]+=1;a[4/2]=9;var r=a', [10, 8, 9]),
    ("遞迴，函式可以寫在後面", "var r=f(3);function f(x){if(x>0)return f(x-1)+2;return 0}", 6),
    ("少給、多給參數", 'function f(a,b){return b==null?"none":b}var r=[f(1),f(1,2),f(1,2,3)]', ["none", 2, 2]),
    ("沒有 return", "function f(){}var r=typeof f()", "undefined"),
    ("return 後面換行", "function f(){return\n1}var r=typeof f()", "undefined"),
    ("記得外面的變數", "var r=(function(){var x=1;return function(){x++;return x}})();r();r=r()", 3),
    ("函式裡的 var 不影響外面", "var r=1;function f(){var r=2}f()", 1),
    ("函式裡的 var 會先佔位置", "var x=1;function f(){var y=x;if(false){var x=2}return y}var r=typeof f()", "undefined"),
    ("函式裡沒宣告的會改到外面", "function f(){r=5}f()", 5),
    ("let 只在大括號裡", "let r=1;{let r=2}", 1),
    ("迴圈的 let 不影響外面", "let i=7;for(let i=0;i<2;i++){let r=i}var r=i", 7),
    ("大括號裡的 var 是外面那一個", "var r=1;{let x=5;var r=x}", 5),
    ("除號不是正則", "var a=8,g=2;var r=a/g/1", 4),
    ("註解", "/* a */var r=1;// b\nr=2", 2),
]

REFUSED = ["1e3", "010", "`a`", "1<<2", "5&3", "~5", "({a:1}).a", "2**3", "zzz", "zzz()", "(5)()", "null.x", "undefined.x", '"abc".foo()', "(255).toString(16)", '"a-b".split("-",1)',
           '"a1b2".match(/\\d/g)', '"aaaa".match(/(a+)+$/)', '"aX".replace("X","$&")', '"aX".replace(/X/,"-")', "[3,1].reverse()", "[,1]", "parseInt+1", "String(parseInt)", '"a"[parseInt]', '"aaaaaaaaaaaaaaaaaaaaaaaa".match(/a?a?a?a?a?a?a?a?a?a?a?a?a?a?b/)', "[1,2", "(1", '"abc', "1=2", "f(1)"]
REFUSED_PROGRAMS = [*(f"var a=[10,20];a[{key}]=99" for key in ("true", "false", "null", '""', '"01"', '"x"', "-1", "9")), "return 5", "break", "var a=[1];a[3]=4", 'var a="abc";a[0]="x"', "switch(1){case 1:}", "try{r=1}catch(e){}", "for(var k in [1])r=k", "function(){", "if(1", "{", "var 1", "a.5", "@",
                    "var e3=7;var r=1e3", "var x=1;x.y=2"]


def same(a, b) -> bool:
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(map(same, a, b))
    if isinstance(a, bool) or isinstance(b, bool) or not isinstance(a, (int, float)) or not isinstance(b, (int, float)):
        return type(a) is type(b) and (a is b or a == b)
    return a == b or (math.isnan(a) and math.isnan(b))


class MiniJsTest(unittest.TestCase):
    def test_values(self):
        for source, want in VALUES:
            with self.subTest(source):
                got = Interpreter().run(f"var r=({source});")["r"]
                self.assertTrue(same(got, want), f"{got!r}，應該是 {want!r}")

    def test_programs(self):
        for name, source, want in PROGRAMS:
            with self.subTest(name):
                got = Interpreter().run(source)["r"]
                self.assertTrue(same(got, want), f"{got!r}，應該是 {want!r}")

    def test_says_no_instead_of_guessing(self):
        for source in [f"var r=({x});" for x in REFUSED] + REFUSED_PROGRAMS:
            with self.subTest(source), self.assertRaises(JsError):
                Interpreter().run(source)

    @unittest.skipUnless(shutil.which("node"), "這台電腦沒有 Node.js")
    def test_answers_are_what_node_says(self):
        cases = [(f"var r=({s});", w) for s, w in VALUES] + [(s, w) for _n, s, w in PROGRAMS]
        script = """const vm=require("vm");const tag=v=>v===undefined?{u:1}:typeof v=="number"&&!isFinite(v)?{n:String(v)}:v&&typeof v=="object"?Array.from(v,tag):v;
            const all=JSON.parse(require("fs").readFileSync(0,"utf8"));
            console.log(JSON.stringify(all.map(s=>{const c=vm.createContext({});vm.runInContext(s,c);return tag(vm.runInContext("r",c))})))"""
        p = subprocess.run(["node", "-e", script], input=json.dumps([s for s, _w in cases]), capture_output=True, encoding="utf-8", timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr[-600:])

        def back(v):
            if isinstance(v, dict):
                return undefined if "u" in v else {"NaN": NAN, "Infinity": INF, "-Infinity": -INF}[v["n"]]
            return [back(x) for x in v] if isinstance(v, list) else v
        for (source, want), said in zip(cases, json.loads(p.stdout), strict=True):
            self.assertTrue(same(back(said), want), f"{source}：Node 說 {said!r}，表上寫 {want!r}")


class LimitTest(unittest.TestCase):
    """頁面是別人寫的：再怎麼寫，都不能讓 MangaGet 卡住、吃光記憶體，或丟出 JsError 以外的錯。"""

    def test_endless_loop_stops(self):
        for source in ("while(true){}", "for(;;);", "do{}while(1)", "function f(){for(;;);}f()"):
            with self.subTest(source), self.assertRaises(JsError):
                Interpreter(max_steps=20_000).run(source)

    def test_doubling_text_stops(self):
        for source in ('var s="abcdefgh";for(;;)s+=s', 'var s="abcdefgh";for(;;)s=[s,s].join(s)', 'var s="abcdefgh";for(;;)s=s.replace("a",s)', 'var a=["abcdefgh"];for(;;)a=[a+a]'):
            with self.subTest(source), self.assertRaises(JsError):
                Interpreter(max_steps=100_000).run(source)

    def test_nested_arrays_stop(self):
        """[a,a] 包 30 層只要跑 30 圈，展開卻有 100 億個字。只要會把陣列變成字的地方，都要擋。"""
        for use in ("String(a)", "a.toString()", '""+a', 'a+""', 'a.join("-")', 'a=="x"', "a==1", "a<1", '"x"<a', "+a", "-a", "a*2", "Number(a)", "parseInt(a)", 'parseInt("1",a)', "unescape(a)",
                    '"x"[a]', "[1][a]", '"x".indexOf(a)', '"x".split(a)', '"x".substring(a)', '"x".charAt(a)', "[1].join(a)", "nn(String(a))"):
            with self.subTest(use), self.assertRaises(JsError):
                Interpreter({"nn": lambda n=0: n}, max_steps=100_000).run(f'var a=["abcdefgh"];for(var i=0;i<30;i++)a=[a,a];var r={use}')

    def test_copies_do_not_fill_the_memory(self):
        """一直從同一條長字串做出新的一條，全部留著。預設的步數上限就要擋得住。"""
        for use in ("s.substring(1)", "s.substr(1)", "s.slice(1)", "s.toLowerCase()", "s.toUpperCase()", 's.replace("a","b")', "unescape(s)", 's.split("")', 's.split("a")', '[s,1].join("")', "s+1"):
            with self.subTest(use):
                tracemalloc.start()
                try:
                    with self.assertRaises(JsError):
                        Interpreter().run(f'var s="abcdefgh";while(s.length<400000)s+=s;var k=[];for(;;)k.push({use})')
                    self.assertLess(tracemalloc.get_traced_memory()[1], 200_000_000)
                finally:
                    tracemalloc.stop()

    def test_slow_reads_stop(self):
        for use in ('s.indexOf("z")', 's.lastIndexOf("z")', "s==t", "s<t", "+s", "parseInt(s)", "s.match(/z/)", "s.match(/a*z/)"):
            with self.subTest(use), self.assertRaises(JsError):
                Interpreter(max_steps=100_000).run(f'var s="aaaaaaaa";while(s.length<100000)s+=s;var t=s+"b";s+="c";for(;;)r={use}')

    def test_looking_at_a_long_text_is_cheap(self):
        """8comic 把每一話的資料串成一條，每一話都從裡面切幾個字。這種正常的用法不能被擋。"""
        i = Interpreter()
        r = i.run('var s="abcdefgh";while(s.length<100000)s+=s;var r="";for(var i=0;i<5000;i++)r=(s+"").substring(i,i+2)+s.substr(i,2)+s.charAt(i)+s[i]+s.slice(i,i+2)')["r"]
        self.assertEqual(len(r), 8)
        self.assertGreater(i.steps, 2_500_000)

    def test_huge_numbers_stay_small(self):
        self.assertEqual(Interpreter().run("var r=3;for(var i=0;i<60;i++)r=r*r")["r"], INF)

    def test_too_deep(self):
        for source in ("function f(){return f()}f()", "var r=" + "(" * 5000 + "1" + ")" * 5000):
            with self.assertRaises(JsError):
                Interpreter().run(source)

    def test_host_functions(self):
        """頁面自己的同名函式不能蓋掉我們給的；拿奇怪的東西來叫，也只會是 JsError。"""
        env = Interpreter({"nn": lambda n=0: f"{int(n):03d}"}).run('function nn(){return "x"}var r=nn(7)')
        self.assertEqual(env["r"], "007")
        for source in ('nn("x")', "nn(1,2,3)", "nn([])"):
            with self.subTest(source), self.assertRaises(JsError):
                Interpreter({"nn": lambda n=0: f"{int(n):03d}"}).run(source)

    def test_cannot_reach_python(self):
        for source in ('"a".__class__', "[].__class__", "parseInt.__globals__"):
            self.assertIs(Interpreter().run(f"var r={source}")["r"], undefined)
        for source in ('"a".format(1)', "[].pop()", 'open("x")', '__import__("os")', "[].__class__.x"):
            with self.subTest(source), self.assertRaises(JsError):
                Interpreter().run(source)

    def test_unescape(self):
        self.assertEqual(js_unescape("%2f%2fimg%2e%u4e2d"), "//img.中")


if __name__ == "__main__":
    unittest.main()
