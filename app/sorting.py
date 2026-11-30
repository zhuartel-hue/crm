"""Sortowanie list po kliknieciu w naglowek kolumny.

Jeden mechanizm dla wszystkich list (faktury, naleznosci, koszty, WZ, oferty...):

* kolejnosc idzie w parametrze adresu ``sort``: ``sort=termin`` rosnaco, ``sort=-termin`` malejaco
  (ten sam zapis nadaje sie dla API); dziala razem z filtrami i limitem, bo sortuje baza danych,
* pierwsze klikniecie w kolumne ustawia jej naturalny kierunek (daty i kwoty od najwiekszej,
  teksty od A), kolejne klikniecie odwraca,
* wybor jest zapamietany dla zalogowanego uzytkownika i danej listy (tabela ``app_settings``),
  ``sort=`` (pusty) wraca do domyslnego,
* na telefonie, gdzie czesc kolumn jest ukryta, jest lista wyboru „Sortuj” (``picker``).
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from urllib.parse import urlencode

from markupsafe import Markup, escape
from sqlalchemy import func
from sqlalchemy.orm import Session

from .models import AppSetting


@dataclass(frozen=True)
class Col:
    label: str
    exprs: tuple
    first_desc: bool = False  # kierunek po pierwszym kliknieciu


def col(label: str, *exprs, desc: bool = False) -> Col:
    return Col(label, exprs, desc)


def text(expr):
    """Tekst bez rozrozniania wielkosci liter."""
    return func.lower(expr)


def parse(raw: str | None) -> tuple[str, bool]:
    raw = (raw or "").strip()
    return (raw[1:], True) if raw.startswith("-") else (raw, False)


def _store_key(user: str, name: str) -> str:
    return "sort:" + hashlib.sha1(f"{user}|{name}".encode()).hexdigest()[:40]


class Sorter:
    def __init__(self, columns: dict[str, Col], key: str, desc: bool, tiebreak=None,
                 path: str = "", params: list[tuple[str, str]] | None = None):
        self.columns = columns
        self.key = key
        self.desc = desc
        self.tiebreak = tiebreak
        self.path = path
        self.params = [(k, v) for k, v in (params or []) if k != "sort"]

    @property
    def value(self) -> str:
        return ("-" if self.desc else "") + self.key

    def order_by(self) -> list:
        exprs = list(self.columns[self.key].exprs)
        if self.tiebreak is not None:
            exprs.append(self.tiebreak)
        return [(e.desc() if self.desc else e.asc()).nulls_last() for e in exprs]

    def apply(self, stmt):
        return stmt.order_by(None).order_by(*self.order_by())

    def next_value(self, key: str) -> str:
        if key == self.key:
            return ("" if self.desc else "-") + key
        return ("-" if self.columns[key].first_desc else "") + key

    def url(self, value: str) -> str:
        return self.path + "?" + urlencode(self.params + [("sort", value)])

    def th(self, key: str, label: str | None = None, cls: str = "", **attrs) -> Markup:
        c = self.columns[key]
        label = c.label if label is None else label
        active = key == self.key
        classes = " ".join(x for x in (cls, "sortable", "sorted" if active else "") if x)
        extra = "".join(f' {k.rstrip("_")}="{escape(v)}"' for k, v in attrs.items() if v)
        aria = f' aria-sort="{"descending" if self.desc else "ascending"}"' if active else ""
        arrow = ("▼" if self.desc else "▲") if active else "↕"
        hint = "Sortuj" + (" odwrotnie" if active else "")
        return Markup(f'<th class="{classes}"{aria}{extra}><a class="sort-link" href="{escape(self.url(self.next_value(key)))}"'
                      f' title="{hint}">{escape(label)}<span class="sort-ar" aria-hidden="true">{arrow}</span></a></th>')

    def picker(self) -> Markup:
        """Lista wyboru kolejnosci (na telefonie)."""
        opts = []
        for key, c in self.columns.items():
            for desc in ((True, False) if c.first_desc else (False, True)):
                v = ("-" if desc else "") + key
                sel = " selected" if v == self.value else ""
                opts.append(f'<option value="{escape(self.url(v))}"{sel}>{escape(c.label)} {"▼" if desc else "▲"}</option>')
        return Markup('<label class="sort-pick only-sm"><span class="muted">Sortuj</span>'
                      '<select aria-label="Sortuj" onchange="location.href=this.value">' + "".join(opts)
                      + "</select></label>")


def resolve(request, db: Session | None, name: str, columns: dict[str, Col], default: str,
            tiebreak=None, remember: bool = True) -> Sorter:
    """Kolejnosc listy: z adresu (i wtedy zapamietaj), z zapamietanej, albo domyslna."""
    raw = request.query_params.get("sort")
    user = request.session.get("user", "") if remember and "session" in request.scope else ""
    store = _store_key(user, name) if user and db is not None else None
    key, desc = parse(default)
    if raw is not None:
        k, d = parse(raw)
        if k in columns:
            key, desc = k, d
        if store:
            _save(db, store, ("-" if desc else "") + key if raw.strip() and k in columns else None)
    elif store:
        row = db.get(AppSetting, store)
        if row is not None:
            k, d = parse(row.value)
            if k in columns:
                key, desc = k, d
    return Sorter(columns, key, desc, tiebreak, request.url.path, list(request.query_params.multi_items()))


def _save(db: Session, store: str, value: str | None) -> None:
    try:
        row = db.get(AppSetting, store)
        if value is None:
            if row is not None:
                db.delete(row)
        elif row is None:
            db.add(AppSetting(key=store, value=value))
        elif row.value != value:
            row.value = value
        else:
            return
        db.commit()
    except Exception:  # zapamietanie to wygoda, nie moze zepsuc listy
        db.rollback()


def th_global(ctx, key: str, label: str, cls: str = "", **attrs) -> Markup:
    """Naglowek w szablonie: sortowalny, gdy lista ma ``sorter`` z ta kolumna, inaczej zwykly."""
    s = ctx.get("sorter")
    if isinstance(s, Sorter) and key in s.columns:
        return s.th(key, label, cls, **attrs)
    extra = "".join(f' {k.rstrip("_")}="{escape(v)}"' for k, v in attrs.items() if v)
    return Markup(f'<th{f" class={chr(34)}{escape(cls)}{chr(34)}" if cls else ""}{extra}>{escape(label)}</th>')
