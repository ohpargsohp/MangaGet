"""
aes.py — AES-CBC 解密（純 Python，只有解密）

有的網站把章節清單和圖片網址加密後放在網頁上，鑰匙也在同一頁，由瀏覽器自己解開。
資料只有幾十 KB，用不著為此多打包一個加密套件。
"""

from __future__ import annotations


def _tables() -> tuple[bytes, bytes, list[bytes]]:
    def times(a: int, b: int) -> int:
        out = 0
        while b:
            out ^= a if b & 1 else 0
            a = (a << 1) ^ (0x11B if a & 0x80 else 0)
            b >>= 1
        return out
    box, p, q = bytearray(256), 1, 1
    while True:                                 # p 走遍所有非零值，q 一直是它的倒數
        p = times(p, 3)
        q = times(q, 0xF6)
        x = q | q << 8
        box[p] = (q ^ x >> 7 ^ x >> 6 ^ x >> 5 ^ x >> 4) & 0xFF ^ 0x63
        if p == 1:
            break
    box[0] = 0x63
    back = bytearray(256)
    for i, v in enumerate(box):
        back[v] = i
    return bytes(box), bytes(back), [bytes(times(i, m) for i in range(256)) for m in (14, 11, 13, 9)]


_BOX, _BACK, (_X14, _X11, _X13, _X9) = _tables()
_SHIFT = [0, 13, 10, 7, 4, 1, 14, 11, 8, 5, 2, 15, 12, 9, 6, 3]


def _round_keys(key: bytes) -> list[bytes]:
    n = len(key) // 4
    words = [key[i:i + 4] for i in range(0, len(key), 4)]
    rcon = 1
    while len(words) < 4 * (n + 7):
        w = words[-1]
        if len(words) % n == 0:
            w = bytes(_BOX[b] for b in w[1:] + w[:1])
            w = bytes([w[0] ^ rcon]) + w[1:]
            rcon = (rcon << 1) ^ (0x11B if rcon & 0x80 else 0)
        elif n > 6 and len(words) % n == 4:
            w = bytes(_BOX[b] for b in w)
        words.append(bytes(a ^ b for a, b in zip(w, words[-n], strict=False)))
    return [b"".join(words[i:i + 4]) for i in range(0, len(words), 4)]


def opens(data: bytes, key: bytes, iv: bytes) -> bytes:
    """只解第一塊，回傳第一個字。用來很快看出鑰匙對不對。"""
    return _decrypt(data[:16], key, iv)[:1]


def decrypt_cbc(data: bytes, key: bytes, iv: bytes) -> bytes:
    """解開並去掉結尾的填充；長度、鑰匙或填充不對就丟 ValueError。"""
    out = _decrypt(data, key, iv)
    pad = out[-1]
    if not 1 <= pad <= 16 or out[-pad:] != bytes([pad]) * pad:
        raise ValueError("AES: bad padding")
    return out[:-pad]


def _decrypt(data: bytes, key: bytes, iv: bytes) -> bytes:
    if len(key) not in (16, 24, 32) or len(iv) != 16 or not data or len(data) % 16:
        raise ValueError("AES: bad length")
    keys = _round_keys(key)[::-1]
    out, before = bytearray(), iv
    for at in range(0, len(data), 16):
        block = data[at:at + 16]
        s = bytes(a ^ b for a, b in zip(block, keys[0], strict=False))
        for k in keys[1:-1]:
            t = [_BACK[s[i]] ^ kb for i, kb in zip(_SHIFT, k, strict=False)]
            s = bytes(
                v for c in (0, 4, 8, 12) for a, b, d, e in (t[c:c + 4],) for v in (
                    _X14[a] ^ _X11[b] ^ _X13[d] ^ _X9[e], _X9[a] ^ _X14[b] ^ _X11[d] ^ _X13[e],
                    _X13[a] ^ _X9[b] ^ _X14[d] ^ _X11[e], _X11[a] ^ _X13[b] ^ _X9[d] ^ _X14[e]))
        out += bytes(_BACK[s[i]] ^ kb ^ pb for i, kb, pb in zip(_SHIFT, keys[-1], before, strict=False))
        before = block
    return bytes(out)
