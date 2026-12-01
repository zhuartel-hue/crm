"""Kod QR do przelewu na fakturze wg Rekomendacji ZBP "Standard 2D" (v1.0, 12.2013):
https://www.zbp.pl/getContentAsset/806da831-e7e0-43e8-b361-c45f922cf529/1b52933d-ceff-4d97-bee2-094d491a3634/2013-12-03_-_Rekomendacja_-_Standard_2D.pdf?language=pl

Pola rozdzielone "|": NIP odbiorcy (10 cyfr) | kod kraju "PL" | rachunek (26 cyfr) | kwota w groszach
(min. 6 cyfr, wiecej zmniejsza miejsce w Rezerwie 3) | nazwa odbiorcy (max 20) | tytul (max 32) | 3 rezerwy.
UTF-8, korekcja bledow L, max 160 znakow. Aplikacja banku po zeskanowaniu wypelnia przelew.
"""
from __future__ import annotations

import io
import re
from decimal import Decimal

import segno

PAYABLE_KINDS = ("vat", "final", "advance", "proforma")
_POLISH = "ąćęłńóśźżĄĆĘŁŃÓŚŹŻ"
_ALLOWED = re.compile(r"[^a-zA-Z0-9 ,./\\\-@#&*" + _POLISH + "]")


def _clean(text: str, n: int) -> str:
    return re.sub(r"\s+", " ", _ALLOWED.sub(" ", text or "")).strip()[:n].strip()


def transfer_string(inv) -> str:
    """Tresc kodu albo "" (brak konta, nie przelew, nic do zaplaty)."""
    c = inv.company
    if inv.kind not in PAYABLE_KINDS or inv.payment_method != "transfer" or inv.to_pay <= 0:
        return ""
    account = re.sub(r"\D", "", re.sub(r"^\s*PL", "", getattr(inv, "pay_account", c.bank_account) or "", flags=re.I))
    if len(account) != 26:
        return ""
    nip = re.sub(r"\D", "", c.nip or "")
    nip = nip if len(nip) == 10 else ""
    grosze = int((Decimal(inv.to_pay) * 100).quantize(Decimal("1")))
    if grosze > 99_999_999:  # ponad 999 999,99 zl: kwote wpisze klient (000000 wg rekomendacji)
        grosze = 0
    name = _clean(c.short_name or c.name, 20) or _clean(c.name, 20)
    title = _clean(inv.display_number, 32)
    out = f"{nip}|PL|{account}|{grosze:06d}|{name}|{title}|||"
    return out if len(out) <= 160 else ""


def svg(data: str, scale: int = 3) -> str:
    buf = io.BytesIO()
    segno.make(data, error="l", micro=False, encoding="utf-8").save(buf, kind="svg", scale=scale, border=4,
                                                                    xmldecl=False, svgns=True, nl=False,
                                                                    omitsize=True)
    return buf.getvalue().decode()


def url_svg(url: str, scale: int = 3) -> str:
    buf = io.BytesIO()
    segno.make(url, error="m", micro=False).save(buf, kind="svg", scale=scale, border=4, xmldecl=False,
                                                 svgns=True, nl=False, omitsize=True)
    return buf.getvalue().decode()
