"""Formularze z reklam Facebooka i Instagrama (Meta Lead Ads) -> kontrahent z notatka na karcie.

Jak dziala:
- Firma podaje ID swojej strony na Facebooku i token strony (token uzytkownika systemowego z Meta Business,
  uprawnienia leads_retrieval, pages_show_list, pages_read_engagement, pages_manage_metadata, pages_manage_ads).
- Co kilka minut zadanie "integrations-sync" pobiera nowe zgloszenia ze wszystkich formularzy strony
  (Graph API: /{page}/leadgen_forms, /{form}/leads). Reklamy na Instagramie korzystaja z tych samych formularzy.
- Zgloszenie: szukamy kontrahenta po e-mailu, potem po telefonie. Gdy go nie ma, zakladamy nowego.
  Na karcie zawsze dochodzi notatka "Zgłoszenie z formularza ..." ze wszystkimi odpowiedziami, a kontrahent
  dostaje "kontakt dzis" (next_contact). Bez dubli: notatka ma source_ref meta-lead:<integracja>:<id leada>.
- Sygnavo tylko czyta zgloszenia; nic nie publikuje i nic nie wysyla do klienta.

Wlasne strony (Sygnavo, Margot, ARI) dzialaja bez przegladu aplikacji przez Meta, bo token nalezy do
administratora strony. Dla klientow Sygnavo potrzebna bedzie weryfikacja firmy i przeglad aplikacji (App Review).
"""
from __future__ import annotations

import datetime as dt
import json
import re

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import clock
from ..models import Contractor, ContractorNote, Integration
from . import http
from .common import IntegrationError, now, parse_time, secrets_of

GRAPH = "https://graph.facebook.com/v24.0"
FIRST_SYNC_DAYS = 30  # Meta trzyma zgloszenia 90 dni; przy pierwszym razie bierzemy 30
MAX_PAGES = 20

# Standardowe pola formularza Meta -> pola kontrahenta. Reszta (wlasne pytania) idzie do notatki.
LABELS = {
    "full_name": "Imię i nazwisko", "first_name": "Imię", "last_name": "Nazwisko", "email": "E-mail",
    "phone_number": "Telefon", "company_name": "Firma", "job_title": "Stanowisko", "city": "Miasto",
    "zip_code": "Kod pocztowy", "post_code": "Kod pocztowy", "street_address": "Ulica", "country": "Kraj",
    "work_email": "E-mail służbowy", "work_phone_number": "Telefon służbowy", "website": "Strona www",
}


def _get(integ: Integration, path: str, params: dict | None = None) -> dict:
    token = secrets_of(integ).get("page_token")
    if not token:
        raise IntegrationError("Brak tokenu strony. Wklej token w ustawieniach integracji.")
    r = http.request("GET", f"{GRAPH}/{path.lstrip('/')}", params={**(params or {}), "access_token": token})
    try:
        body = r.json()
    except ValueError:
        body = {}
    if r.status_code >= 400 or "error" in body:
        err = body.get("error") or {}
        code = err.get("code")
        if code in (190, 102):
            raise IntegrationError("Facebook: token wygasł albo jest nieprawidłowy. Wygeneruj nowy token strony.")
        if code in (10, 200, 283) or "permission" in str(err.get("message", "")).lower():
            raise IntegrationError("Facebook: token nie ma uprawnień do zgłoszeń (leads_retrieval). "
                                   "Dodaj uprawnienia i wygeneruj token jeszcze raz.")
        raise IntegrationError(f"Facebook odpowiedział błędem: {str(err.get('message') or r.status_code)[:200]}")
    return body


def _paged(integ: Integration, path: str, params: dict) -> list[dict]:
    out: list[dict] = []
    body = _get(integ, path, params)
    for _ in range(MAX_PAGES):
        out.extend(body.get("data") or [])
        after = ((body.get("paging") or {}).get("cursors") or {}).get("after")
        if not (body.get("paging") or {}).get("next") or not after:
            break
        body = _get(integ, path, {**params, "after": after})
    return out


def normalize_page(v: str) -> str:
    s = (v or "").strip()
    m = re.search(r"(\d{6,})", s)
    if not m:
        raise IntegrationError("Podaj ID strony na Facebooku (same cyfry, jest w Ustawieniach strony → Informacje).")
    return m.group(1)


def test(integ: Integration) -> str:
    """Sprawdza token i zwraca nazwe strony."""
    page = integ.settings.get("page_id") or ""
    data = _get(integ, page, {"fields": "name"})
    forms = _paged(integ, f"{page}/leadgen_forms", {"fields": "id,name,status", "limit": 100})
    integ.settings = {**integ.settings, "forms": len(forms)}
    return (data.get("name") or "Strona na Facebooku")[:120]


def _answers(lead: dict) -> list[tuple[str, str]]:
    out = []
    for f in lead.get("field_data") or []:
        name = str(f.get("name") or "")
        vals = ", ".join(str(x) for x in (f.get("values") or []) if x not in (None, ""))
        if vals:
            out.append((name, vals))
    return out


def _digits(v: str) -> str:
    return "".join(ch for ch in (v or "") if ch.isdigit())


def _find(db: Session, company_id: int, email: str, phone: str) -> Contractor | None:
    if email and "@" in email:
        c = db.scalar(select(Contractor).where(Contractor.company_id == company_id,
                                               func.lower(Contractor.email).like(f"%{email.lower()}%"))
                      .order_by(Contractor.id).limit(1))
        if c is not None:
            return c
    d = _digits(phone)[-9:]
    if len(d) == 9:
        cands = db.scalars(select(Contractor).where(Contractor.company_id == company_id, Contractor.phone != "")
                           .order_by(Contractor.id)).all()
        for c in cands:
            if _digits(c.phone)[-9:] == d:
                return c
    return None


def save_lead(db: Session, integ: Integration, lead: dict, form_name: str = "") -> tuple[Contractor, bool] | None:
    """Zapisuje jedno zgloszenie. Zwraca (kontrahent, nowy?) albo None, gdy juz bylo."""
    lid = str(lead.get("id") or "")
    if not lid:
        return None
    ref = f"meta-lead:{integ.id}:{lid}"[:120]
    if db.scalar(select(ContractorNote.id).join(Contractor).where(Contractor.company_id == integ.company_id,
                                                                  ContractorNote.source_ref == ref)):
        return None
    ans = _answers(lead)
    a = {k: v for k, v in ans}
    email = (a.get("email") or a.get("work_email") or "").strip()
    phone = (a.get("phone_number") or a.get("work_phone_number") or "").strip()
    person = (a.get("full_name") or f"{a.get('first_name', '')} {a.get('last_name', '')}").strip()
    firm = (a.get("company_name") or "").strip()
    c = _find(db, integ.company_id, email, phone)
    created = c is None
    if created:
        c = Contractor(company_id=integ.company_id, name=(firm or person or email or phone or "Zgłoszenie z reklamy")[:300],
                       is_company=bool(firm), email=email[:200], phone=phone[:40],
                       city=(a.get("city") or "")[:100], postal_code=(a.get("zip_code") or a.get("post_code") or "")[:10],
                       street=(a.get("street_address") or "")[:200], website=(a.get("website") or "")[:200],
                       customer_type="", notes="", source_ref=ref)
        db.add(c)
        db.flush()
    else:
        if email and not c.email:
            c.email = email[:200]
        if phone and not c.phone:
            c.phone = phone[:40]
    when = parse_time(lead.get("created_time")) or now()
    where = "Instagrama" if str(lead.get("platform") or "").lower() in ("ig", "instagram") else "Facebooka"
    head = f"Zgłoszenie z formularza reklamy ({where})"
    if form_name:
        head += f": {form_name}"
    lines = [head]
    for k in ("campaign_name", "adset_name", "ad_name"):
        if lead.get(k):
            lines.append({"campaign_name": "Kampania", "adset_name": "Grupa reklam", "ad_name": "Reklama"}[k]
                         + f": {lead[k]}")
    if firm and person:
        lines.append(f"Osoba: {person}")
    lines.append("")
    lines += [f"{LABELS.get(k, k.replace('_', ' ').capitalize())}: {v}" for k, v in ans]
    db.add(ContractorNote(contractor_id=c.id, at=clock.to_local(when), author="Facebook/Instagram", text="\n".join(lines),
                          source_ref=ref))
    today = clock.today_local()
    if c.next_contact is None or c.next_contact > today:
        c.next_contact = today
    db.flush()
    return c, created


def sync(db: Session, integ: Integration) -> dict:
    page = integ.settings.get("page_id") or ""
    if not page:
        raise IntegrationError("Podaj ID strony na Facebooku.")
    start = now()
    if integ.cursor:
        try:
            frm = dt.datetime.fromisoformat(integ.cursor) - dt.timedelta(minutes=10)
        except ValueError:
            frm = start - dt.timedelta(days=FIRST_SYNC_DAYS)
    else:
        frm = start - dt.timedelta(days=int(integ.settings.get("first_days") or FIRST_SYNC_DAYS))
    ts = int(frm.replace(tzinfo=dt.UTC).timestamp())
    forms = _paged(integ, f"{page}/leadgen_forms", {"fields": "id,name,status", "limit": 100})
    new = known = people = 0
    last_contractor = None
    for f in forms:
        leads = _paged(integ, f"{f['id']}/leads", {
            "fields": "id,created_time,field_data,ad_name,adset_name,campaign_name,form_id,platform",
            "filtering": json.dumps([{"field": "time_created", "operator": "GREATER_THAN", "value": ts}]),
            "limit": 100})
        for lead in leads:
            res = save_lead(db, integ, lead, f.get("name") or "")
            if res is None:
                known += 1
                continue
            new += 1
            people += 1 if res[1] else 0
            last_contractor = res[0].id
    integ.cursor = start.replace(microsecond=0).isoformat()
    integ.settings = {**integ.settings, "forms": len(forms)}
    return {"new": new, "updated": 0, "known": known, "new_contractors": people, "last": last_contractor}
