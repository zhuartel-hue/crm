"""Cala rozmowa przy otwartym mailu (wlasciciel 5.12.2026: "jak wejde w skrzynke odbiorcza powinienem widziec tez
historie mailowa tego watku", bez przelaczania na Wyslane).

Watek skladamy z:
1. naglowkow: In-Reply-To odpowiedzi wskazuje Message-ID maila, na ktory odpowiada (tak robi Gmail, iPhone, Sygnavo);
2. gdy odpowiedz nie ma In-Reply-To albo oryginal nie jest w Sygnavo (np. historia z Firmao, odpowiedz z innego
   programu): odpowiedz ("Re:", "Odp:"...) dolacza do NAJBLIZSZEGO wczesniejszego maila o tym samym temacie i z ta
   sama osoba po drugiej stronie (najwyzej 180 dni wczesniej). Nowy mail bez "Re:" zawsze zaczyna nowa rozmowe,
   wiec dwa osobne "Zapytanie" od tej samej osoby nie skleja sie w jedno.

Izolacja: tylko maile skrzynek TEJ SAMEJ firmy (company_id), bez roboczych, zaplanowanych, spamu i kosza.
"""
from __future__ import annotations

import datetime as dt
import re

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..models import MailAccount, MailMessage
from .service import addresses, html_to_text

# Przedrostki odpowiedzi i przekazania w roznych programach i jezykach.
_PREFIX = re.compile(r"^\s*((re|odp|odp\.|aw|sv|antw|r|fw|fwd|pd|wg|tr|rif|enc)\s*(\[\d+\])?\s*:\s*)+", re.I)
_REPLY = re.compile(r"^\s*(re|odp|odp\.|aw|sv|antw|r|rif)\s*(\[\d+\])?\s*:", re.I)
MAX_GAP = dt.timedelta(days=180)
LIMIT = 200  # najwiecej maili w jednej rozmowie (ochrona przed bardzo dlugimi watkami)


def subject_key(s: str) -> str:
    return " ".join(_PREFIX.sub("", s or "").lower().split())


def is_reply(s: str) -> bool:
    return bool(_REPLY.match(s or ""))


def _people(m: MailMessage, own: set[str]) -> set[str]:
    found = {a.lower() for _, a in addresses(m.from_addr or "")}
    for v in (m.to_addrs, m.cc_addrs):
        found |= {a.lower() for _, a in addresses(v or "")}
    return {a for a in found if a and a not in own}


def _visible(company_id: int):
    return (MailAccount.company_id == company_id, MailMessage.direction.in_(("in", "out")),
            MailMessage.box.notin_(("spam", "kosz")))


def conversation(db: Session, m: MailMessage) -> list[MailMessage]:
    """Wszystkie maile rozmowy, do ktorej nalezy m (z m), od najstarszego. Jeden mail = brak rozmowy."""
    if m.account is None or m.direction not in ("in", "out") or m.box in ("spam", "kosz"):
        return [m]
    company_id = m.account.company_id
    base = select(MailMessage).join(MailAccount, MailAccount.id == MailMessage.account_id).where(*_visible(company_id))
    pool: dict[int, MailMessage] = {m.id: m}

    # 1) wszystko polaczone naglowkami (kilka krokow w gore i w dol watku)
    ids = {x for x in (m.message_id, m.in_reply_to) if x}
    asked: set[str] = set()
    for _ in range(8):
        ids -= asked
        if not ids or len(pool) >= LIMIT:
            break
        asked |= ids
        rows = db.scalars(base.where(or_(MailMessage.message_id.in_(ids), MailMessage.in_reply_to.in_(ids)))
                          .limit(LIMIT)).all()
        new = [r for r in rows if r.id not in pool]
        for r in new:
            pool[r.id] = r
        ids = {x for r in new for x in (r.message_id, r.in_reply_to) if x}

    # 2) ten sam temat: kandydaci do dolaczenia odpowiedzi bez naglowkow
    key = subject_key(m.subject)
    if key:
        words = [w for w in key.split() if len(w) > 2][:3] or [key]
        q = base
        for w in words:
            q = q.where(MailMessage.subject.ilike(f"%{w}%"))
        for r in db.scalars(q.order_by(MailMessage.date.desc()).limit(LIMIT)).all():
            if subject_key(r.subject) == key:
                pool.setdefault(r.id, r)

    own = {a.email.lower() for a in db.scalars(select(MailAccount).where(MailAccount.company_id == company_id)).all()}
    own |= {(a.username or "").lower() for a in db.scalars(
        select(MailAccount).where(MailAccount.company_id == company_id)).all() if a.username}
    msgs = list(pool.values())
    by_msgid: dict[str, list[MailMessage]] = {}
    for r in msgs:
        if r.message_id:
            by_msgid.setdefault(r.message_id, []).append(r)

    parent: dict[int, int] = {r.id: r.id for r in msgs}

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def join(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb

    # ta sama wiadomosc w dwoch kopiach (np. wyslana z jednej skrzynki firmy do drugiej)
    for same in by_msgid.values():
        for r in same[1:]:
            join(same[0].id, r.id)
    linked: set[int] = set()
    for r in msgs:
        if r.in_reply_to and r.in_reply_to in by_msgid:
            join(r.id, by_msgid[r.in_reply_to][0].id)
            linked.add(r.id)
    # odpowiedz bez naglowka (albo z naglowkiem do maila spoza Sygnavo): najblizszy wczesniejszy z tym tematem i osoba
    far = dt.datetime(1970, 1, 1)
    ordered = sorted(msgs, key=lambda r: (r.date or far, r.id))
    for i, r in enumerate(ordered):
        if r.id in linked or not is_reply(r.subject) or subject_key(r.subject) != key or not key:
            continue
        who = _people(r, own)
        for prev in reversed(ordered[:i]):
            if subject_key(prev.subject) != key or prev.message_id and prev.message_id == r.message_id:
                continue
            if r.date and prev.date and r.date - prev.date > MAX_GAP:
                break
            other = _people(prev, own)
            if (who & other) if (who or other) else prev.account_id == r.account_id:
                join(r.id, prev.id)
                break

    root = find(m.id)
    out, seen_ids = [], set()
    for r in ordered:
        if find(r.id) != root:
            continue
        # jedna kopia tej samej wiadomosci (pierwszenstwo: otwarty mail)
        if r.message_id and r.message_id in seen_ids and r.id != m.id:
            continue
        if r.message_id:
            seen_ids.add(r.message_id)
        out.append(r)
    if m not in out:
        out.append(m)
        out.sort(key=lambda r: (r.date or far, r.id))
    return out[:LIMIT]


_L = r"[^\n]{0,200}?(?:\n[^\n]{0,200}?)?"  # naglowek cytatu bywa zawiniety na dwie linie
_QUOTE_HEAD = re.compile(
    r"^[ \t]*(?:"
    r"(?:On|Am|Le|El|Il)\b" + _L + r"\b(?:wrote|schrieb|a écrit|escribió|ha scritto)\s*:"
    r"|(?:W dniu|Dnia)\b" + _L + r"napisał(?:\(a\)|a)?\s*:"
    r"|[^\n]{0,200}?\bnapisał\(a\)\s*:"
    r"|-{2,}\s*(?:Original Message|Oryginalna wiadomość|Wiadomość oryginalna|Forwarded message|Przekazana wiadomość)\s*-{2,}"
    r")",
    re.I | re.M)


def split_quote(text: str) -> tuple[str, str]:
    """Tresc maila bez cytatu poprzednich wiadomosci (cytat osobno, do rozwiniecia)."""
    t = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    cut = None
    mh = _QUOTE_HEAD.search(t)
    if mh and mh.start() > 0:
        cut = mh.start()
    mq = re.search(r"^>", t, re.M)
    if mq and mq.start() > 0 and (cut is None or mq.start() < cut):
        cut = mq.start()
    if cut is None:
        return t.strip(), ""
    return t[:cut].rstrip(), t[cut:].strip()


def body_of(m: MailMessage) -> str:
    return m.body_text if (m.body_text or "").strip() else html_to_text(m.body_html or "")
