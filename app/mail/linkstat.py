"""Czy klient otworzyl link z maila: strona platnosci faktury (/zaplac/<token>).

Bez pikseli i bez sledzenia otwarcia maila. Liczymy tylko wejscie klienta na nasza strone platnosci:
- wpis powstaje po sygnale od czlowieka (ruch myszy, dotyk, przewiniecie, klawisz albo 8 s widocznej strony,
  albo klik "Zaplac"); skanery linkow w poczcie (Outlook Safe Links, Mimecast, podglady linkow) zwykle
  pobieraja strone bez tego i nie wykonuja skryptu,
- pomijamy znane roboty po User-Agent i zalogowanych uzytkownikow Sygnavo tej organizacji (wlasciciel
  sprawdzajacy link),
- zapisujemy tylko czas i rodzaj urzadzenia; bez IP.
Strona platnosci jest jedna dla faktury (ten sam link jest w mailu, w PDF i w kodzie QR), wiec przy mailu
piszemy "klient otworzyl strone platnosci", a nie "kliknal w mailu".
"""
from __future__ import annotations

import datetime as dt
import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Company, MailMessage, OnlinePayment, PayLink, PayLinkVisit
from .dsn import LOCAL_TZ, now_local

DEDUP = dt.timedelta(minutes=10)
_BOT = re.compile(r"bot\b|bot/|crawl|spider|slurp|preview|scan|headless|phantom|python|curl|wget|java/|okhttp|"
                  r"go-http|httpclient|libwww|axios|node-fetch|facebookexternalhit|whatsapp|telegram|skype|slack|"
                  r"discord|linkedin|microsoft office|ms-office|office/|outlook|safelinks|proofpoint|mimecast|"
                  r"barracuda|symantec|trendmicro|forti|sophos|kaspersky|eset|avast|googleimageproxy|"
                  r"google-safety|apple-mail|yahoo|bingpreview|lighthouse|pingdom|uptime|monitor", re.I)


def is_bot(ua: str) -> bool:
    ua = ua or ""
    return not ua.startswith("Mozilla/") or bool(_BOT.search(ua))


def device_of(ua: str) -> str:
    return "telefon" if re.search(r"Mobi|Android|iPhone|iPad", ua or "") else "komputer"


def _own_user(db: Session, session_user_id, company: Company) -> bool:
    if not session_user_id:
        return False
    from ..models import User
    u = db.get(User, session_user_id)
    return u is not None and (company.organisation_id is None or u.organisation_id == company.organisation_id)


def record_visit(db: Session, link: PayLink, ua: str, session_user_id=None) -> PayLinkVisit | None:
    """Zapisuje wejscie klienta. Zwraca wpis albo None (robot, wlasciciel, powtorka w ciagu DEDUP)."""
    if is_bot(ua) or _own_user(db, session_user_id, link.company):
        return None
    now = now_local()
    last = db.scalar(select(PayLinkVisit.at).where(PayLinkVisit.link_id == link.id)
                     .order_by(PayLinkVisit.at.desc()).limit(1))
    if last is not None and now - last < DEDUP:
        return None
    v = PayLinkVisit(company_id=link.company_id, link_id=link.id, at=now, device=device_of(ua))
    db.add(v)
    db.flush()
    return v


def _local(utc: dt.datetime | None) -> dt.datetime | None:
    if utc is None:
        return None
    return utc.replace(tzinfo=dt.UTC).astimezone(LOCAL_TZ).replace(tzinfo=None)


def _when(t: dt.datetime) -> str:
    today = now_local().date()
    return t.strftime("%H:%M") if t.date() == today else t.strftime("%d.%m %H:%M")


def statuses(db: Session, mails) -> dict[int, dict]:
    """Dla wyslanych maili z faktura: {mail_id: {"key": "opened"|"paid", "label", "title"}}."""
    out_mails = [m for m in mails if m.direction == "out" and m.invoice_id and m.date]
    if not out_mails:
        return {}
    inv_ids = {m.invoice_id for m in out_mails}
    links = {l.invoice_id: l.id for l in db.scalars(select(PayLink).where(PayLink.invoice_id.in_(inv_ids)))}
    if not links:
        return {}
    visits: dict[int, list[PayLinkVisit]] = {}
    for v in db.scalars(select(PayLinkVisit).where(PayLinkVisit.link_id.in_(links.values())).order_by(PayLinkVisit.at)):
        visits.setdefault(v.link_id, []).append(v)
    paid: dict[int, dt.datetime] = {}
    for p in db.scalars(select(OnlinePayment).where(OnlinePayment.link_id.in_(links.values()),
                                                    OnlinePayment.state == "paid", OnlinePayment.sandbox.is_(False))):
        t = _local(p.paid_at)
        if t is not None and (p.link_id not in paid or t < paid[p.link_id]):
            paid[p.link_id] = t
    res = {}
    for m in out_mails:
        lid = links.get(m.invoice_id)
        if lid is None:
            continue
        pt = paid.get(lid)
        if pt is not None and pt >= m.date:
            res[m.id] = {"key": "paid", "label": "Zapłacono " + _when(pt),
                         "title": f"Klient zapłacił online {pt.strftime('%d.%m.%Y %H:%M')}."}
            continue
        vs = [v for v in visits.get(lid, []) if v.at >= m.date]
        if vs:
            first, last = vs[0], vs[-1]
            more = f" Wejść: {len(vs)}, ostatnio {last.at.strftime('%d.%m.%Y %H:%M')}." if len(vs) > 1 else ""
            res[m.id] = {"key": "opened", "label": "Otwarto " + _when(first.at),
                         "title": (f"Klient otworzył stronę płatności {first.at.strftime('%d.%m.%Y %H:%M')} "
                                   f"({first.device}).{more} Ten sam link jest też w PDF faktury i w kodzie QR.")}
    return res


def for_mails(db: Session, mails) -> dict[int, dict]:
    """Oba statusy dla listy maili: {mail_id: {"dsn": {...}|None, "link": {...}|None}}."""
    from . import dsn
    links = statuses(db, mails)
    now = now_local()
    out = {}
    for m in mails:
        d = dsn.status(m, now)
        lk = links.get(m.id)
        if d or lk:
            out[m.id] = {"dsn": d, "link": lk}
    return out
