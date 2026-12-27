"""
secret.py — 把密碼鎖起來再存檔

Windows 用系統的 DPAPI：只有同一台電腦、同一個使用者打得開，把設定檔複製到別台就讀不出來。
其他系統沒有這個，照原樣存（畫面上會說）。
"""

from __future__ import annotations

import base64
import sys

CAN_LOCK = sys.platform == "win32"


def _dpapi(data: bytes, lock: bool) -> bytes:
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_char))]
    crypt = ctypes.WinDLL("crypt32", use_last_error=True)
    do = crypt.CryptProtectData if lock else crypt.CryptUnprotectData
    do.argtypes = [ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(Blob)]
    do.restype = wintypes.BOOL
    raw = ctypes.create_string_buffer(data, len(data))
    out = Blob()
    if not do(ctypes.byref(Blob(len(data), ctypes.cast(raw, ctypes.POINTER(ctypes.c_char)))), None, None, None, None, 1, ctypes.byref(out)):
        raise OSError(ctypes.get_last_error(), "DPAPI")         # 1 = 不要跳任何視窗
    try:
        return ctypes.string_at(out.data, out.size)
    finally:
        free = ctypes.WinDLL("kernel32").LocalFree
        free.argtypes = [ctypes.c_void_p]
        free(out.data)


def lock(text: str) -> str:
    if not text:
        return ""
    return "dpapi:" + base64.b64encode(_dpapi(text.encode(), True)).decode() if CAN_LOCK else "plain:" + text


def unlock(saved: str) -> str | None:
    """打不開（換了電腦、檔案被改過）回 None，要請使用者重填。"""
    how, _, body = str(saved or "").partition(":")
    if how == "plain":
        return body
    if how == "dpapi" and CAN_LOCK:
        try:
            return _dpapi(base64.b64decode(body, validate=True), False).decode()
        except (OSError, ValueError):
            return None
    return None if saved else ""
