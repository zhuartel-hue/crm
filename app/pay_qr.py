"""Kod QR do przelewu wg rekomendacji ZBP ("Standard 2D" dla aplikacji bankowych w Polsce).

Tresc: NIP|PL|rachunek (26 cyfr)|kwota w groszach (6 cyfr)|odbiorca (max 20)|tytul (max 32)|||
Klient skanuje kod w aplikacji banku i ma wypelniony przelew. Kwota max 9 999,99 zl (6 cyfr groszy);
powyzej, bez polskiego rachunku albo przy zaplaconym dokumencie kodu nie pokazujemy.
"""
from __future__ import annotations

import io
import re
import unicodedata
from decimal import Decimal

import segno

PAYABLE_KINDS = ("vat", "final", "advance", "proforma")


def _ascii(text: str, size: int) -> str:
    text = unicodedata.normalize("NFKD", (text or "").replace("ł", "l").replace("Ł", "L"))
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = re.sub(r"[^A-Za-z0-9 .,/\-]", " ", text)
    return " ".join(text.split())[:size].strip()


def payload(nip: str, account: str, amount: Decimal, name: str, title: str) -> str:
    acc = re.sub(r"\D", "", account or "")
    if len(acc) != 26 or amount is None or amount <= 0 or amount > Decimal("9999.99"):
        return ""
    grosze = int((amount * 100).quantize(Decimal("1")))
    nip = re.sub(r"\D", "", nip or "")
    return f"{nip if len(nip) == 10 else ''}|PL|{acc}|{grosze:06d}|{_ascii(name, 20)}|{_ascii(title, 32)}|||"


def for_invoice(inv) -> str:
    """Tresc kodu dla faktury (do zaplaty: brutto minus wplaty) albo "" gdy kod nie ma sensu."""
    c = inv.company
    if inv.status != "issued" or inv.kind not in PAYABLE_KINDS or inv.payment_method != "transfer" or c is None:
        return ""
    due = Decimal(inv.to_pay or 0)
    return payload(c.nip, getattr(inv, "pay_account", c.bank_account), due, c.short_name or c.name, inv.number or "")


def svg(text: str, scale: int = 3) -> str:
    if not text:
        return ""
    out = io.BytesIO()
    segno.make(text, error="m", micro=False).save(out, kind="svg", scale=scale, border=4, xmldecl=False,
                                                  svgns=True, nl=False, omitsize=True)
    return out.getvalue().decode()


def invoice_svg(inv, scale: int = 3) -> str:
    return svg(for_invoice(inv), scale)
