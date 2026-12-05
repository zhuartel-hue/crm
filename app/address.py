"""Adres w trzech polach (ulica, kod, miasto) zamiast jednego pola tekstowego.

Dokumenty (faktura, WZ, zamowienie, oferta, faktura cykliczna) trzymaja kopie adresu jako tekst
"ulica\\nkod miasto": tak drukuja sie PDF-y i tak KSeF dostaje AdresL1/AdresL2. Formularze pokazuja
trzy osobne pola i skladaja z nich ten tekst. Dane kontrahenta i firmy maja osobne kolumny od poczatku.
"""
from __future__ import annotations

import re

POSTAL_RE = re.compile(r"(?<!\d)(\d{2})\s*(?:-+|\.)?\s*(\d{3})(?!\d)")


def norm_postal(code: str) -> str:
    """'89 - 600' / '89 600' -> '89-600'. Inne formaty (np. niemieckie 10115) zostaja jak sa."""
    code = (code or "").strip()
    m = re.fullmatch(r"(\d{2})\s*(?:-+|\.)\s*(\d{3})|(\d{2})\s+(\d{3})", code)
    if m and m.group(3):
        return f"{m.group(3)}-{m.group(4)}"
    return f"{m.group(1)}-{m.group(2)}" if m else code


def join(street: str, postal: str, city: str) -> str:
    street, city = (street or "").strip(), (city or "").strip()
    line2 = f"{norm_postal(postal)} {city}".strip()
    return "\n".join(x for x in (street, line2) if x)


def split(text: str) -> tuple[str, str, str, bool]:
    """Tekst adresu -> (ulica, kod, miasto, pewne). pewne=False, gdy trzeba bylo zgadywac."""
    lines = [ln.strip().strip(",").strip() for ln in (text or "").replace("\r", "").split("\n")]
    lines = [ln for ln in lines if ln]
    if not lines:
        return "", "", "", True
    # Szukamy kodu pocztowego od konca: "89-600 Chojnice" albo "Prochowa 5, 89-600 Chojnice".
    for i in range(len(lines) - 1, -1, -1):
        ln = lines[i]
        m = None
        for m_ in POSTAL_RE.finditer(ln):
            m = m_
        if m is None:
            continue
        before = ln[: m.start()].strip().strip(",").strip()
        city = ln[m.end():].strip().strip(",").strip()
        street_parts = lines[:i] + ([before] if before else [])
        if not city and i + 1 < len(lines):  # "89-600" w jednej linii, miasto w nastepnej
            city = lines[i + 1]
            rest = lines[i + 2:]
        else:
            rest = lines[i + 1:]
        street = ", ".join(street_parts)
        ok = bool(street and city) and not rest
        if rest:
            street = ", ".join([street] + rest) if street else ", ".join(rest)
        return street, norm_postal(m.group(0)), city, ok
    if len(lines) == 2:
        return lines[0], "", lines[1], False
    if len(lines) == 1 and not re.search(r"\d", lines[0]):
        return "", "", lines[0], False  # sama miejscowosc (np. wies bez ulicy), bez kodu
    return ", ".join(lines), "", "", False


def from_form(form, name: str) -> str:
    """Adres z formularza: z trzech pol name__street/__postal/__city, a gdy ich nie ma, ze starego pola name."""
    keys = (f"{name}__street", f"{name}__postal", f"{name}__city")
    if any(k in form for k in keys):
        return join(*(form.get(k) or "" for k in keys))
    return (form.get(name) or "").strip()
