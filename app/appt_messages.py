"""Recepcja → Wiadomosci: automatyczne wiadomosci do klientek (wlasciciel 2026-12-05).

Zasada (AppointmentMessageRule): kanal (e-mail albo SMS), kiedy (X godzin przed wizyta, X godzin po wizycie,
zaraz po umowieniu), komu (wszystkie klientki albo tylko wizyty danej osoby / uslugi), tresc ze znacznikami, wl./wyl.
Nowe zasady sa wylaczone: nic nie wychodzi do klientek, dopoki salon sam ich nie wlaczy.

Zadanie w tle (jobs.py "appt-messages") co kilka minut wysyla nalezne wiadomosci, tylko 8:00-20:59 czasu polskiego.
Kazda wiadomosc zostawia wpis w appointment_messages (jedna na zasade i wizyte), wiec nic nie wychodzi dwa razy;
wpis jest takze wtedy, gdy klientka nie ma e-maila/telefonu (status "pominieta"), zeby recepcja widziala dlaczego.
E-mail wychodzi ze skrzynki wybranej w zasadzie (domyslnie pierwszej aktywnej skrzynki firmy) z jej marka/logo,
SMS przez modul SMS (app/sms.py). Dawne przypomnienie SMS z ustawien SMS przechodzi tu jako zasada (migrate_sms).
"""
from __future__ import annotations

import datetime as dt
import html
import logging

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import clock, features
from . import sms as sms_mod
from .models import (Appointment, AppointmentMessage, AppointmentMessageRule, Company, Integration, MailAccount,
                     Organisation, SmsMessage)

log = logging.getLogger("sygnavo.appt-messages")

QUIET_FROM, QUIET_TO = 8, 21  # wysylamy tylko 8:00-20:59 czasu polskiego
AFTER_WINDOW = dt.timedelta(days=3)  # „po wizycie”: nie nadrabiamy starszych wizyt (np. po awarii)
HOURS_CHOICES = {"before": (1, 2, 3, 6, 12, 24, 48, 72), "after": (0, 1, 2, 3, 6, 24, 48, 72, 168), "booked": (0,)}
SENT_SMS_TAG = "przypomnienie o wizycie"  # created_by SMS-ow dawnego przypomnienia (app/sms_reminders.py)

TAGS = {
    "imie": "imię klientki (pierwsze słowo nazwy)",
    "klient": "imię i nazwisko klientki",
    "data": "dzień wizyty, np. 12.12",
    "dzien": "dzień tygodnia, np. piątek",
    "godzina": "godzina wizyty, np. 14:30",
    "usluga": "usługi z wizyty",
    "osoba": "kto przyjmuje (np. kosmetolog)",
    "gabinet": "gabinet / urządzenie",
    "firma": "nazwa firmy (skrócona)",
    "telefon_firmy": "telefon firmy",
    "adres_firmy": "adres firmy",
    "link_potwierdzenia": "link: klientka potwierdza albo odwołuje wizytę jednym kliknięciem",
    "logo": "logo (tylko e-mail, w miejscu znacznika)",
}

DEFAULTS = [
    dict(name="Przypomnienie o wizycie (e-mail)", channel="email", trigger="before", hours=24,
         subject="Przypomnienie: wizyta {data} o {godzina} – {firma}",
         body="Dzień dobry {imie},\n\nprzypominamy o wizycie w {dzien} {data} o godz. {godzina}: {usluga}.\n"
              "Potwierdź albo odwołaj wizytę: {link_potwierdzenia}\n"
              "Możesz też zadzwonić: {telefon_firmy}.\n\nDo zobaczenia!\n{firma}\n{adres_firmy}\n{logo}"),
    dict(name="Przypomnienie o wizycie (SMS)", channel="sms", trigger="before", hours=24, subject="",
         body="Przypominamy o wizycie {data} o {godzina} w {firma}. Potwierdz lub odwolaj: {link_potwierdzenia}"),
    dict(name="Podziękowanie za wizytę", channel="email", trigger="after", hours=3,
         subject="Dziękujemy za wizytę – {firma}",
         body="Dzień dobry {imie},\n\ndziękujemy za dzisiejszą wizytę ({usluga}). Mamy nadzieję, że jesteś zadowolona.\n"
              "Zapraszamy ponownie: {telefon_firmy}.\n\nPozdrawiamy\n{firma}\n{logo}"),
    dict(name="Potwierdzenie umówienia wizyty", channel="email", trigger="booked", hours=0,
         subject="Potwierdzenie wizyty {data} o {godzina} – {firma}",
         body="Dzień dobry {imie},\n\npotwierdzamy wizytę w {dzien} {data} o godz. {godzina}: {usluga}.\n"
              "Adres: {adres_firmy}. W razie zmiany prosimy o kontakt: {telefon_firmy}.\n\nDo zobaczenia!\n{firma}\n{logo}"),
]

DAYS_FULL = ["poniedziałek", "wtorek", "środa", "czwartek", "piątek", "sobota", "niedziela"]


# ---------------------------------------------------------------- zasady

def rules(db: Session, company_id: int) -> list[AppointmentMessageRule]:
    return list(db.scalars(select(AppointmentMessageRule).where(AppointmentMessageRule.company_id == company_id)
                           .order_by(AppointmentMessageRule.position, AppointmentMessageRule.id)))


def ensure_defaults(db: Session, company_id: int) -> list[AppointmentMessageRule]:
    """Przy pierwszym otwarciu: gotowe zasady (wylaczone). Dawne przypomnienie SMS przechodzi tu z tymi samymi
    ustawieniami (i dalej dziala, jesli bylo wlaczone)."""
    have = rules(db, company_id)
    if have:
        return have
    for i, d in enumerate(DEFAULTS):
        db.add(AppointmentMessageRule(company_id=company_id, position=i, active=False, **d))
    db.flush()
    migrate_sms(db, company_id)
    return rules(db, company_id)


def migrate_sms(db: Session, company_id: int) -> None:
    from . import sms_reminders
    integ = db.scalar(select(Integration).where(Integration.company_id == company_id, Integration.kind == "sms"))
    if integ is None:
        return
    st = sms_reminders.settings_of(integ)
    rule = next((r for r in rules(db, company_id) if r.channel == "sms" and r.trigger == "before"), None)
    if rule is None:
        return
    rule.hours, rule.body = st["hours"], st["text"]
    if st["on"]:
        set_active(db, rule, True)
    s = dict(integ.settings)
    s["remind"] = False
    s["remind_moved"] = True  # ustawienia SMS pokazuja odnosnik do Recepcja → Wiadomosci
    integ.settings = s


def moved(db: Session, company_id: int) -> bool:
    """Czy firma ma juz Wiadomosci w Recepcji (wtedy dawne przypomnienie SMS nie dziala osobno)."""
    return db.scalar(select(AppointmentMessageRule.id).where(AppointmentMessageRule.company_id == company_id)
                     .limit(1)) is not None


def set_active(db: Session, rule: AppointmentMessageRule, on: bool) -> None:
    if on and not rule.active:
        rule.active_since = clock.now_local().replace(microsecond=0)
        rule.since_appointment_id = db.scalar(select(func.max(Appointment.id))
                                              .where(Appointment.company_id == rule.company_id)) or 0
    rule.active = on


def apply_form(db: Session, rule: AppointmentMessageRule, form, company_id: int) -> None:
    """Formularz zasady. ValueError z komunikatem dla recepcji."""
    from . import appointments as appt
    rule.name = (form.get("name") or "").strip()[:120]
    rule.channel = form.get("channel") if form.get("channel") in ("email", "sms") else "email"
    rule.trigger = form.get("trigger") if form.get("trigger") in HOURS_CHOICES else "before"
    try:
        hours = int(form.get("hours") or 0)
    except ValueError:
        hours = -1
    rule.hours = hours if hours in HOURS_CHOICES[rule.trigger] else HOURS_CHOICES[rule.trigger][0]
    staff = appt.own_resource(db, company_id, form.get("staff_id"), "person") if form.get("staff_id") else None
    rule.staff_id = staff.id if staff else None
    from .models import Product
    pid = form.get("product_id") or ""
    p = db.get(Product, int(pid)) if pid.isdigit() else None
    rule.product_id = p.id if p is not None and p.company_id == company_id else None
    aid = form.get("account_id") or ""
    acc = db.get(MailAccount, int(aid)) if aid.isdigit() else None
    rule.account_id = acc.id if acc is not None and acc.company_id == company_id else None
    rule.subject = (form.get("subject") or "").strip()[:200]
    rule.body = (form.get("body") or "").strip()[:5000]
    if not rule.name:
        raise ValueError("Wpisz nazwę wiadomości, np. „Przypomnienie dzień przed”.")
    if not rule.body:
        raise ValueError("Wpisz treść wiadomości.")
    if rule.channel == "email" and not rule.subject:
        raise ValueError("Wpisz temat e-maila.")
    if rule.channel == "sms" and len(rule.body) > sms_mod.MAX_LEN:
        raise ValueError(f"SMS może mieć najwyżej {sms_mod.MAX_LEN} znaków.")


def when_label(rule: AppointmentMessageRule) -> str:
    if rule.trigger == "booked":
        return "zaraz po umówieniu wizyty"
    h = rule.hours
    span = ("od razu" if h == 0 else f"{h // 24} {'dzień' if h == 24 else 'dni'}" if h % 24 == 0
            else f"{h} godz.")
    if rule.trigger == "before":
        return f"{span} przed wizytą"
    return "zaraz po wizycie" if h == 0 else f"{span} po wizycie"


def who_label(rule: AppointmentMessageRule) -> str:
    parts = []
    if rule.staff is not None:
        parts.append(f"wizyty: {rule.staff.name}")
    if rule.product is not None:
        parts.append(f"usługa: {rule.product.name}")
    return ", ".join(parts) or "wszystkie klientki"


# ---------------------------------------------------------------- tresc

# ---------------------------------------------------------------- link „potwierdzam / odwoluje” dla klientki

def token(a: Appointment) -> str:
    """Podpisany identyfikator wizyty do linku w wiadomosci (nie da sie zgadnac innej wizyty)."""
    import hashlib
    import hmac

    from .config import SECRET_KEY
    sig = hmac.new(SECRET_KEY.encode(), f"wizyta:{a.id}:{a.company_id}".encode(), hashlib.sha256).hexdigest()[:20]
    return f"{a.id}-{sig}"


def by_token(db: Session, t: str) -> Appointment | None:
    import hmac
    aid = (t or "").split("-", 1)[0]
    a = db.get(Appointment, int(aid)) if aid.isdigit() else None
    return a if a is not None and hmac.compare_digest(token(a), t or "") else None


def confirm_link(a: Appointment) -> str:
    from . import config
    return f"{(config.PUBLIC_URL or '').rstrip('/')}/wizyta/{token(a)}"


def context(a: Appointment, company: Company) -> dict:
    c = a.contractor
    name = (c.name if c else "").strip()
    addr = ", ".join(x for x in (company.street, f"{company.postal_code} {company.city}".strip()) if x)
    return {"imie": name.split(" ")[0] if name else "", "klient": name, "data": f"{a.start_at:%d.%m}",
            "dzien": DAYS_FULL[a.start_at.weekday()], "godzina": f"{a.start_at:%H:%M}", "usluga": a.title,
            "osoba": a.staff.name if a.staff else "", "gabinet": a.room.name if a.room else "",
            "firma": company.short_name or company.name, "telefon_firmy": company.phone or "", "adres_firmy": addr,
            "link_potwierdzenia": confirm_link(a)}


def sample(company: Company) -> dict:
    addr = ", ".join(x for x in (company.street, f"{company.postal_code} {company.city}".strip()) if x)
    d = clock.today_local() + dt.timedelta(days=1)
    return {"imie": "Anna", "klient": "Anna Kowalska", "data": f"{d:%d.%m}", "dzien": DAYS_FULL[d.weekday()],
            "godzina": "14:30", "usluga": "Mezoterapia igłowa", "osoba": "Ewa Nowak", "gabinet": "Gabinet 1",
            "firma": company.short_name or company.name, "telefon_firmy": company.phone or "",
            "adres_firmy": addr, "link_potwierdzenia": "https://app.sygnavo.com/wizyta/123-przyklad"}


def render(text: str, ctx: dict, channel: str) -> str:
    from .mail_templates import LOGO_MARK
    out = text or ""
    for k, v in ctx.items():
        out = out.replace("{" + k + "}", v)
    out = out.replace("{logo}", LOGO_MARK if channel == "email" else "")
    return "\n".join(line.rstrip() for line in out.split("\n")).strip()


# ---------------------------------------------------------------- wysylka

def _account(db: Session, rule: AppointmentMessageRule) -> MailAccount | None:
    if rule.account is not None and rule.account.active:
        return rule.account
    return db.scalar(select(MailAccount).where(MailAccount.company_id == rule.company_id, MailAccount.active)
                     .order_by(MailAccount.id).limit(1))


def send_one(db: Session, rule: AppointmentMessageRule, company: Company, to: str, subject: str, body: str,
             contractor_id: int | None = None, appointment_id: int | None = None, actor: str = "") -> str:
    """Wysyla jedna wiadomosc. Zwraca adres/telefon odbiorcy. Blad: ValueError z komunikatem."""
    if rule.channel == "sms":
        phone = sms_mod.normalize_phone(to)
        integ = sms_mod.integration(db, company.id)
        if sms_mod.provider_for(integ) is None:
            raise ValueError("SMS nie jest gotowy: włącz moduł SMS w Ustawieniach → SMS.")
        x = SmsMessage(company_id=company.id, contractor_id=contractor_id, appointment_id=appointment_id, phone=phone,
                       body=body[:sms_mod.MAX_LEN], status="waiting", created_by=(actor or rule.name)[:100],
                       direction="out", provider_ref="", error="")
        db.add(x)
        sms_mod.deliver(db, x, integ)
        if x.status == "error":
            raise ValueError(x.error or "SMS nie wyszedł.")
        return phone
    from .mail import service as mail
    acc = _account(db, rule)
    if acc is None:
        raise ValueError("Firma nie ma skrzynki e-mail: dodaj ją w Ustawieniach → Poczta.")
    try:
        mail.send(db, acc, to, subject, body, body_html=_html(body))
    except mail.MailError as e:
        raise ValueError(str(e)) from None
    return to


def _html(body: str) -> str:
    from .mail_templates import LOGO_MARK
    esc = html.escape(body).replace(html.escape(LOGO_MARK), LOGO_MARK)
    return "<div>" + esc.replace("\n", "<br>") + "</div>"


def _recipient(rule: AppointmentMessageRule, a: Appointment) -> str:
    c = a.contractor
    if c is None:
        return ""
    if rule.channel == "sms":
        for ph in (c.phone, c.phone2):
            try:
                return sms_mod.normalize_phone(ph)
            except ValueError:
                continue
        return ""
    return ((c.email or "").replace(";", ",").split(",")[0]).strip()


def due(db: Session, rule: AppointmentMessageRule, now: dt.datetime) -> list[Appointment]:
    done = select(AppointmentMessage.appointment_id).where(AppointmentMessage.rule_id == rule.id)
    cond = [Appointment.company_id == rule.company_id, Appointment.contractor_id.is_not(None),
            Appointment.id.not_in(done)]
    if rule.trigger == "before":
        cond += [Appointment.status.in_(("planned", "confirmed")), Appointment.start_at > now,
                 Appointment.start_at <= now + dt.timedelta(hours=rule.hours)]
    elif rule.trigger == "after":
        since = max(rule.active_since or now, now - AFTER_WINDOW)
        cond += [Appointment.status.in_(("planned", "confirmed", "done")),
                 Appointment.end_at <= now - dt.timedelta(hours=rule.hours),
                 Appointment.end_at > since - dt.timedelta(hours=rule.hours)]
    else:  # booked
        cond += [Appointment.status.in_(("planned", "confirmed")), Appointment.start_at > now,
                 Appointment.id > rule.since_appointment_id]
    if rule.staff_id:
        cond.append(Appointment.staff_id == rule.staff_id)
    rows = list(db.scalars(select(Appointment).where(*cond).order_by(Appointment.start_at).limit(200)))
    if rule.product_id:
        rows = [a for a in rows if any(i.product_id == rule.product_id for i in a.items)]
    return rows


def _log(db: Session, rule: AppointmentMessageRule, a: Appointment, to: str, status: str, error: str = "") -> bool:
    """Wpis „wyslano/pominieto”. False, gdy ktos (drugi proces) juz zapisal te wiadomosc."""
    db.add(AppointmentMessage(company_id=rule.company_id, rule_id=rule.id, appointment_id=a.id, channel=rule.channel,
                              recipient=to[:200], status=status, error=error[:300],
                              created_at=clock.now_local().replace(microsecond=0)))
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        return False
    return True


def run(db: Session, now: dt.datetime | None = None) -> int:
    """Zadanie w tle: wysyla nalezne wiadomosci wszystkich firm. Zwraca liczbe wyslanych."""
    now = now or clock.now_local()
    if not (QUIET_FROM <= now.hour < QUIET_TO):
        return 0
    n = 0
    active = list(db.scalars(select(AppointmentMessageRule).where(AppointmentMessageRule.active)
                             .order_by(AppointmentMessageRule.company_id, AppointmentMessageRule.position)))
    for rule in active:
        company = db.get(Company, rule.company_id)
        org = db.get(Organisation, company.organisation_id) if company and company.organisation_id else None
        if company is None or not features.enabled(org, "wizyty"):
            continue
        if rule.channel == "sms" and not (features.enabled(org, "sms")
                                          and sms_mod.provider_for(sms_mod.integration(db, company.id))):
            continue  # SMS nie dziala: nic nie zapisujemy, wyjdzie po wlaczeniu (jesli jeszcze aktualne)
        for a in due(db, rule, now):
            if rule.channel == "sms" and rule.trigger == "before" and db.scalar(select(SmsMessage.id).where(
                    SmsMessage.appointment_id == a.id, SmsMessage.created_by == SENT_SMS_TAG).limit(1)):
                _log(db, rule, a, "", "skipped", "Przypomnienie SMS wysłane wcześniej (dawne ustawienia SMS).")
                db.commit()
                continue
            to = _recipient(rule, a)
            if not to:
                why = "Klientka nie ma telefonu komórkowego." if rule.channel == "sms" else "Klientka nie ma e-maila."
                _log(db, rule, a, "", "skipped", why)
                db.commit()
                continue
            # Najpierw wpis (unikalny), potem wysylka: przerwa w polowie nie wysle nikomu drugi raz.
            if not _log(db, rule, a, to, "sent"):
                continue
            ctx = context(a, company)
            try:
                send_one(db, rule, company, to, render(rule.subject, ctx, rule.channel),
                         render(rule.body, ctx, rule.channel), contractor_id=a.contractor_id, appointment_id=a.id,
                         actor=rule.name)
                n += 1
            except ValueError as e:
                row = db.scalar(select(AppointmentMessage).where(AppointmentMessage.rule_id == rule.id,
                                                                 AppointmentMessage.appointment_id == a.id))
                if row is not None:
                    row.status, row.error = "error", str(e)[:300]
                log.warning("Wiadomosc %s (wizyta %s) nie wyszla: %s", rule.id, a.id, e)
            db.commit()
    return n


def recent(db: Session, company_id: int, limit: int = 50) -> list[AppointmentMessage]:
    return list(db.scalars(select(AppointmentMessage).where(AppointmentMessage.company_id == company_id)
                           .order_by(AppointmentMessage.created_at.desc(), AppointmentMessage.id.desc()).limit(limit)))
