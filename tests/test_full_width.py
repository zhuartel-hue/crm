"""Zasada właściciela (5.12.2026): każdy ekran i każda tabela na całą szerokość okna przeglądarki.

Karty, siatki, formularze i sekcje stron programu nie mogą mieć max-width (od 480 px w górę), bo wtedy
przy szerokim oknie i większych literach zostaje puste miejsce z prawej (Konto miało 980 px).
Wolno ograniczać tylko pojedyncze pola, obrazki i strony publiczne jednego okienka (logowanie, rejestracja).
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "app"
LIMIT = 480
# strony publiczne / wydruki / maile, nie ekrany programu
SKIP_FILES = {"legal.html", "pay_page.html", "statement_too_big.html", "report_doc.html", "assistant_history.html"}
SKIP_NAMES = ("mail", "pdf", "login", "signup", "appt_public", "offer_")
# selektory CSS, ktore celowo maja limit (okienka logowania/rejestracji, pole wyszukiwania)
ALLOWED_CSS = (".login", ".gs{", ".signup", ".mbar-q", ".appt-pub", ".prac-sigbox")  # sigbox = pole podpisu palcem
DECL = re.compile(r"(?<![(\w-])max-width\s*:\s*(\d+)px")


def _bad_css(text: str, where: str) -> list[str]:
    out = []
    for rule in re.finditer(r"([^{}]*)\{([^{}]*)\}", text):
        sel, body = rule.group(1).strip(), rule.group(2)
        for m in DECL.finditer(body):
            if int(m.group(1)) >= LIMIT and not any(a.rstrip("{") in sel for a in ALLOWED_CSS):
                out.append(f"{where}: {sel[-60:]} {{max-width:{m.group(1)}px}}")
    return out


def test_no_page_level_max_width_in_css():
    bad = _bad_css((ROOT / "static" / "app.css").read_text(), "app.css")
    assert not bad, "Ekrany mają być na całą szerokość:\n" + "\n".join(bad)


def test_no_page_level_max_width_in_templates():
    bad = []
    for f in sorted((ROOT / "templates").rglob("*.html")):
        if f.name in SKIP_FILES or any(n in f.name for n in SKIP_NAMES):
            continue
        text = f.read_text()
        for m in re.finditer(r"<(\w+)[^>]*style=\"([^\"]*)\"", text):
            tag, style = m.group(1).lower(), m.group(2)
            if tag in ("input", "select", "img", "textarea", "button", "label", "span", "a"):
                continue
            for d in DECL.finditer(style):
                if int(d.group(1)) >= LIMIT:
                    bad.append(f"{f.name}: <{tag} style=…max-width:{d.group(1)}px>")
        for block in re.findall(r"<style>(.*?)</style>", text, re.S):
            bad += _bad_css(block, f.name)
    assert not bad, "Ekrany mają być na całą szerokość:\n" + "\n".join(bad)
