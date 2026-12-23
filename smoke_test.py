"""
smoke_test.py — headless 冒煙測試（不開 GUI）

延續 JComicDownloader 重構時的 SmokeTest 設計：每次改動後驗證
「URL → 路由 → 章節清單解析」這條最脆弱的路徑仍正常。
可選擇性測試圖片解析（第 3 層）。

用法：
    python smoke_test.py                          測試內建 DM5 網址（僅章節清單）
    python smoke_test.py <URL>                    測試指定網址
    python smoke_test.py <URL> --images           連同第一章圖片解析一起測

Exit code：0=全通過  1=有失敗（可串腳本判斷）
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from core.http_gateway import HttpGateway, HttpPolicy
from core.parser_engine import parse_chapter_list, resolve_images
from core.site_registry import SiteRegistry

DEFAULT_URLS = ["https://www.dm5.com/manhua-shenlechui/"]


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    test_images = "--images" in sys.argv
    urls = args or DEFAULT_URLS

    base = Path(__file__).parent
    gw = HttpGateway(HttpPolicy(), logger=lambda m: print("  [log]", m))
    registry = SiteRegistry(base / "sites", logger=lambda m: print("  [reg]", m))
    registry.load()

    print("=" * 50)
    print(" MangaKit 冒煙測試")
    print(f" UA: {gw.policy.user_agent}")
    print(f" 已載入站台: {[c.key for c in registry.all_sites()]}")
    print("=" * 50)

    passed = failed = 0
    for url in urls:
        print(f"\n[TEST] {url}")
        if _test_one(gw, registry, url, test_images):
            passed += 1
            print(f"[PASS] {url}")
        else:
            failed += 1
            print(f"[FAIL] {url}")

    print("\n" + "=" * 50)
    print(f" 結果: {passed} 通過 / {failed} 失敗")
    print("=" * 50)
    return 1 if failed else 0


def _test_one(gw, registry, url, test_images) -> bool:
    cfg = registry.resolve(url)
    if not cfg:
        print("  無法路由：沒有站台設定匹配此網址")
        return False
    print(f"  路由 → {cfg.key} ({cfg.name})")
    try:
        result = parse_chapter_list(gw, cfg, url)
    except Exception as exc:  # noqa: BLE001
        print(f"  解析例外: {exc}")
        return False

    if not result.chapters:
        print(f"  章節數為 0，診斷: {result.debug}")
        return False

    print(f"  作品: {result.comic_title}")
    print(f"  章節數: {len(result.chapters)}")
    for ch in result.chapters[:3]:
        print(f"    - {ch.title} -> {ch.url}")
    if len(result.chapters) > 3:
        last = result.chapters[-1]
        print(f"    - {last.title} -> {last.url}")

    if test_images:
        first = result.chapters[-1]  # 最舊一話通常最穩定
        print(f"  [images] 解析章節: {first.title}")
        try:
            imgs = resolve_images(gw, cfg, first.url)
        except Exception as exc:  # noqa: BLE001
            print(f"  圖片解析例外: {exc}")
            return False
        print(f"  圖片數: {len(imgs)}")
        for u in imgs[:2]:
            print(f"    - {u}")
        if not imgs:
            print("  [warn] 圖片數為 0，第 3 層可能需針對站台改版調整 plugin")
            return False
    return True


if __name__ == "__main__":
    sys.exit(main())
