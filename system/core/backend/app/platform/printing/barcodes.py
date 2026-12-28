"""A code as the bars a scanner reads back exactly as it was given.

EAN-13 and EAN-8 for a valid factory number, Code 128 for anything else a keyboard can type. A 13-digit
number that starts with 0 is written in Code 128 too: many readers report such an EAN-13 as 12 digits
(a UPC-A), and the till would not find it.

`qr` is for a phone's camera: an address, not a product.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

_L = ("0001101", "0011001", "0010011", "0111101", "0100011", "0110001", "0101111", "0111011", "0110111", "0001011")
_R = tuple(p.translate(str.maketrans("01", "10")) for p in _L)
_G = tuple(p[::-1] for p in _R)
_FIRST = ("LLLLLL", "LLGLGG", "LLGGLG", "LLGGGL", "LGLLGG", "LGGLLG", "LGGGLL", "LGLGLG", "LGLGGL", "LGGLGL")
# Code 128: the widths of each symbol's bars and spaces, by value; 103-105 start A, B and C, 106 stops.
_128 = (
    "212222 222122 222221 121223 121322 131222 122213 122312 132212 221213 221312 231212 112232 122132 122231 113222 123122 123221 "
    "223211 221132 221231 213212 223112 312131 311222 321122 321221 312212 322112 322211 212123 212321 232121 111323 131123 131321 "
    "112313 132113 132311 211313 231113 231311 112133 112331 132131 113123 113321 133121 313121 211331 231131 213113 213311 213131 "
    "311123 311321 331121 312113 312311 332111 314111 221411 431111 111224 111422 121124 121421 141122 141221 112214 112412 122114 "
    "122411 142112 142211 241211 221114 413111 241112 134111 111242 121142 121241 114212 124112 124211 411212 421112 421211 212141 "
    "214121 412121 111143 111341 131141 114113 114311 411113 411311 113141 114131 311141 411131 211412 211214 211232 2331112"
).split()
_START_B, _START_C, _TO_B, _STOP = 104, 105, 100, 106

# Bar widths a label printer draws exactly: whole dots of 0.125 mm (203 dpi). One dot is too fine for
# a hand scanner, so a code that doesn't fit at two dots doesn't fit.
MODULES_MM = (Decimal("0.5"), Decimal("0.375"), Decimal("0.25"))


@dataclass(frozen=True)
class Bars:
    kind: str
    bits: str   # one character a module: "1" is a bar
    quiet: int  # the empty modules a scanner needs on each side

    def module_mm(self, width_mm: Decimal, margin_mm: Decimal) -> Decimal | None:
        """The widest bars that fit a label: the code inside its margins and the empty sides inside its
        edges. None when it doesn't fit."""
        return next((m for m in MODULES_MM if len(self.bits) * m <= width_mm - 2 * margin_mm
                     and (len(self.bits) + 2 * self.quiet) * m <= width_mm), None)

    def svg(self, module_mm: Decimal, height_mm: Decimal) -> str:
        """The bars, `module_mm` wide each and `height_mm` tall."""
        path, at, n = [], 0, len(self.bits)
        while at < n:
            end = at
            while end < n and self.bits[end] == self.bits[at]:
                end += 1
            if self.bits[at] == "1":
                path.append(f"M{at} 0h{end - at}v1h-{end - at}z")
            at = end
        return (f'<svg class="bars" viewBox="0 0 {n} 1" preserveAspectRatio="none" shape-rendering="crispEdges" '
                f'style="width:{n * module_mm}mm;height:{height_mm}mm"><path d="{"".join(path)}"/></svg>')


def check_digit(digits: str) -> str:
    """The last digit of an EAN whose other digits are these."""
    total = sum(int(d) * (3 if i % 2 == 0 else 1) for i, d in enumerate(reversed(digits)))
    return str(-total % 10)


def _is_ean(code: str, length: int) -> bool:
    return len(code) == length and code.isascii() and code.isdigit() and check_digit(code[:-1]) == code[-1]


def _code128(code: str) -> str:
    if code.isdigit() and len(code) >= 4:  # pairs of digits, half as wide; an odd last one on its own
        even = len(code) // 2 * 2
        values = [_START_C, *(int(code[i:i + 2]) for i in range(0, even, 2))]
        if even < len(code):
            values += [_TO_B, ord(code[-1]) - 32]
    else:
        values = [_START_B, *(ord(c) - 32 for c in code)]
    values += [(values[0] + sum(i * v for i, v in enumerate(values[1:], 1))) % 103, _STOP]
    return "".join(("1" if i % 2 == 0 else "0") * int(w) for v in values for i, w in enumerate(_128[v]))


def encode(code: str) -> Bars | None:
    """The bars of `code`; None for one that has no bars (empty, or with letters beyond ASCII)."""
    if not code or not all(32 <= ord(c) <= 126 for c in code):
        return None
    if _is_ean(code, 13) and code[0] != "0":
        left = "".join((_L if side == "L" else _G)[int(d)] for side, d in zip(_FIRST[int(code[0])], code[1:7], strict=True))
        return Bars("ean13", f"101{left}01010{''.join(_R[int(d)] for d in code[7:])}101", 11)
    if _is_ean(code, 8):
        return Bars("ean8", f"101{''.join(_L[int(d)] for d in code[:4])}01010{''.join(_R[int(d)] for d in code[4:])}101", 7)
    return Bars("code128", _code128(code), 10)


def qr(value: str, size_mm: int) -> str:
    """A QR code. The empty edge a camera needs, four of its squares, is the page's to leave."""
    from reportlab.graphics.barcode.qrencoder import QRCode, QRErrorCorrectLevel

    drawn = QRCode(None, QRErrorCorrectLevel.M)
    drawn.addData(value)
    drawn.make()
    n = drawn.getModuleCount()
    path = "".join(f"M{x} {y}h1v1h-1z" for y in range(n) for x in range(n) if drawn.isDark(y, x))
    return (f'<svg class="qr" viewBox="0 0 {n} {n}" shape-rendering="crispEdges" '
            f'style="width:{size_mm}mm;height:{size_mm}mm"><path d="{path}"/></svg>')
