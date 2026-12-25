"""gui/odd_dialog.py — 新話突然多得不對勁時，請使用者看一下：照抓，還是略過"""

from __future__ import annotations

from core.i18n import tr
from gui.check_list import PickDialog
from gui.widgets import button, put


class OddDialog(PickDialog):
    """books 是 Engine._held_books() 的結果。answer 是 "take" 照抓、"drop" 略過；chosen() 是打勾的那幾部。"""

    def __init__(self, win, books: list[tuple], pick: str = ""):
        super().__init__(win, "突然多出來的話",
                         "這些漫畫一下子多了很多話，多半是網站整批改了名稱或網址，不是真的有新話，所以先沒有抓。"
                         "不確定的話，先按取消，再點那部漫畫看它的章節，要抓的話自己選。", "是新的，照抓")
        self.answer = ""
        self.drop_btn = button("不是新的，略過", lambda: self._decide("drop"), name="soft")
        self.drop_btn.setAutoDefault(False)
        self.foot.insertWidget(self.foot.count() - 1, self.drop_btn)
        self.ok_btn.setObjectName("soft")               # 兩邊一樣顯眼，也都不是「預設」，免得隨手按 Enter 就抓一整部
        self.ok_btn.setDefault(False)
        self.ok_btn.setAutoDefault(False)
        for book in books:
            title, chapters, url, why = book
            names = [c.title for c in chapters[:4]] + ["…"] * (len(chapters) > 4)
            text = tr("{n} 話：{names}", n=len(chapters), names=names)
            self.list.add(f"{title}\n{why}\n{text}", book, tip="\n".join(c.title for c in chapters[:40]), on=pick in ("", url))
        self.refresh()

    def accept(self) -> None:
        self._decide("take")

    def _decide(self, answer: str) -> None:
        self.answer = answer
        super().accept()

    def refresh(self) -> None:
        super().refresh()
        put(self.where, "{n} 部", n=self.list.possible())
        n = sum(len(b[1]) for b in self.chosen())
        self.drop_btn.setEnabled(n > 0)
        put(self.hint, "已選 {n} 話", n=n)
