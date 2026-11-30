"""Wspolne wyszukiwanie tekstu na listach: bez wielkosci liter i bez polskich znakow, w dowolnym miejscu pola.

"muz" znajdzie "Muzeum", "MUŻYK" i "Mużyk"; "lodz" znajdzie "Łódź". Kazde slowo frazy musi pasowac do ktoregos
z pol (np. "jan chojnice" = nazwa i miasto). Cyfry frazy (od 3) szukane sa tez w NIP bez myslnikow i spacji,
wiec "555-173" i "555173" znajda ten sam NIP.

W SQL zamieniamy znaki z ogonkami funkcja translate() (Postgres ma ja wbudowana, SQLite dostaje ja w db.py),
potem lower(): po zamianie zostaja same litery ASCII, wiec lower() dziala niezaleznie od ustawien bazy.
"""
import unicodedata

from sqlalchemy import and_, func, or_, true

_EXTRA = "ĄĆĘŁŃÓŚŹŻąćęłńóśźżÄÖÜäöüÁÉÍÚÝáéíúýÀÈÌÒÙàèìòùÂÊÎÔÛâêîôûČĎĚŇŘŠŤŮŽčďěňřšťůžÇçÑñÕõÃã"


def _base(ch: str) -> str:
    if ch in "Łł":
        return "L" if ch == "Ł" else "l"
    return unicodedata.normalize("NFD", ch)[0]


FROM = _EXTRA
TO = "".join(_base(c) for c in _EXTRA)
_TABLE = str.maketrans(FROM, TO)


def fold(s: str | None) -> str:
    """Tekst bez ogonkow i malymi literami (to samo, co robi folded() w SQL)."""
    s = (s or "").translate(_TABLE)
    s = "".join(c for c in unicodedata.normalize("NFD", s) if not unicodedata.combining(c))
    return s.lower()


def folded(col):
    return func.lower(func.translate(func.coalesce(col, ""), FROM, TO))


def _digits_only(col):
    return func.replace(func.replace(func.coalesce(col, ""), "-", ""), " ", "")


def _esc(s: str) -> str:
    return s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def words(q: str | None) -> list[str]:
    return [w for w in fold(q).split() if w]


def match(q: str | None, *cols, nip_cols=()):
    """Warunek: kazde slowo frazy jest w ktoryms z pol (cols + nip_cols). Pusta fraza = zawsze prawda."""
    ws = words(q)
    if not ws:
        return true()
    digits = "".join(ch for ch in (q or "") if ch.isdigit())
    if len(digits) >= 3 and all(ch.isdigit() or ch in "- " for ch in (q or "").strip().upper().removeprefix("PL")):
        # Sam numer (NIP, telefon, numer dokumentu): cyfry razem, bez myslnikow i spacji.
        like = f"%{digits}%"
        return or_(*[_digits_only(c).like(like) for c in (*nip_cols, *cols)])
    all_cols = (*cols, *nip_cols)
    return and_(*[or_(*[folded(c).like(f"%{_esc(w)}%", escape="\\") for c in all_cols]) for w in ws])
