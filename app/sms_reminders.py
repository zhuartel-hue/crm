"""SMS z przypomnieniem o wizycie (modul Wizyty i grafik + wlaczony SMS w Integracjach).

Ustawienia w integracji SMS firmy (settings_json): ``remind`` (wl./wyl.), ``remind_hours`` (ile godzin przed wizyta,
domyslnie 24), ``remind_text`` (tresc ze znacznikami {data}, {godzina}, {firma}, {usluga}).
Zadanie w tle co kilka minut wysyla po jednym przypomnieniu na wizyte (sms_messages.appointment_id), tylko dla wizyt
zaplanowanych lub potwierdzonych, tylko miedzy 8:00 a 21:00 w Warszawie (wczesniejsze przypomnienia wychodza o 8:00,
jesli wizyta jest jeszcze przed nami).
"""
from __future__ import annotations

import datetime as dt
import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import clock, features
from . import sms as sms_mod
from .models import Appointment, Company, Integration, Organisation, SmsMessage

log = logging.getLogger("sygnavo.sms")

DEFAULT_HOURS = 24
DEFAULT_TEXT = "Przypominamy o wizycie {data} o {godzina} w {firma}. W razie zmiany prosimy o kontakt."
QUIET_FROM, QUIET_TO = 8, 21  # wysylamy tylko 8:00-20:59 czasu warszawskiego
HOURS_CHOICES = (2, 3, 24, 48)


def settings_of(integ: Integration) -> dict:
    s = integ.settings
    try:
        hours = int(s.get("remind_hours") or DEFAULT_HOURS)
    except (TypeError, ValueError):
        hours = DEFAULT_HOURS
    return {"on": bool(s.get("remind")), "hours": hours if hours in HOURS_CHOICES else DEFAULT_HOURS,
            "text": (s.get("remind_text") or DEFAULT_TEXT).strip()}


def render(text: str, a: Appointment, company: Company) -> str:
    vals = {"data": a.start_at.strftime("%d.%m"), "godzina": a.start_at.strftime("%H:%M"),
            "firma": company.short_name or company.name, "usluga": a.title}
    out = text
    for k, v in vals.items():
        out = out.replace("{" + k + "}", v)
    return out[:sms_mod.MAX_LEN]


def phone_of(a: Appointment) -> str:
    c = a.contractor
    for ph in ((c.phone if c else ""), (c.phone2 if c else "")):
        try:
            return sms_mod.normalize_phone(ph)
        except ValueError:
            continue
    return ""


def due(db: Session, integ: Integration, now_local: dt.datetime) -> list[Appointment]:
    st = settings_of(integ)
    until = now_local + dt.timedelta(hours=st["hours"])
    sent = select(SmsMessage.appointment_id).where(SmsMessage.appointment_id.is_not(None),
                                                    SmsMessage.company_id == integ.company_id)
    return db.scalars(select(Appointment).where(
        Appointment.company_id == integ.company_id, Appointment.status.in_(("planned", "confirmed")),
        Appointment.start_at > now_local, Appointment.start_at <= until, Appointment.contractor_id.is_not(None),
        Appointment.id.not_in(sent)).order_by(Appointment.start_at).limit(200)).all()


def run(db: Session) -> int:
    """Zadanie w tle: wysyla nalezne przypomnienia. Zwraca liczbe zapisanych SMS-ow."""
    now = clock.now_local()
    if not (QUIET_FROM <= now.hour < QUIET_TO):
        return 0
    n = 0
    rows = db.scalars(select(Integration).where(Integration.kind == "sms", Integration.state != "off")).all()
    for integ in rows:
        if not settings_of(integ)["on"]:
            continue
        from . import appt_messages
        if appt_messages.moved(db, integ.company_id):
            continue  # firma ma Recepcja → Wiadomosci: tam jest przypomnienie SMS (bez podwojnych SMS-ow)
        company = db.get(Company, integ.company_id)
        org = db.get(Organisation, company.organisation_id) if company and company.organisation_id else None
        if company is None or not features.enabled(org, "wizyty") or not features.enabled(org, "sms"):
            continue
        if sms_mod.provider_for(integ) is None:
            continue  # konto SMS nie dziala: nie zapisujemy przypomnien, ktore nigdy by nie wyszly
        text = settings_of(integ)["text"]
        for a in due(db, integ, now):
            phone = phone_of(a)
            if not phone:
                continue
            x = SmsMessage(company_id=a.company_id, contractor_id=a.contractor_id, appointment_id=a.id, phone=phone,
                           body=render(text, a, company), status="waiting", created_by="przypomnienie o wizycie",
                           direction="out", provider_ref="", error="")
            db.add(x)
            sms_mod.deliver(db, x, integ)
            db.commit()  # po kazdym SMS-ie: przerwa w polowie nie wysle nikomu drugiego przypomnienia
            n += 1
    return n
