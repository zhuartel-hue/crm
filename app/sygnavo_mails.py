"""Maile Sygnavo do klientow abonamentu (wlascicieli firm z rejestracji), wysylane z info@sygnavo.com.

Wzory systemowe (SYSTEM) maja domyslna tresc w kodzie; operator zmienia je w Panelu Sygnavo -> Maile (wiersz
w sygnavo_templates nadpisuje domyslny, "Przywroc domyslny" go usuwa). Kazdy wzor ma ustawienie "dopiero po moim
zatwierdzeniu": wtedy mail czeka w kolejce (sygnavo_mails, status "czeka"), az operator kliknie Wyslij.
Link aktywacyjny wychodzi zawsze od razu (bez niego klient nie dokonczy rejestracji).
Wlasne maile operatora (szablony bez key) wysyla on sam do wybranych firm; jego klikniecie jest zatwierdzeniem.
Wysylka idzie w zadaniu w tle (account-mail), nigdy w zadaniu HTTP.
"""
from __future__ import annotations

import datetime as dt
import logging
import math

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from . import clock, config, features, tenancy
from .mail_templates import LOGO_MARK, render, render_html, text_to_html
from .models import Organisation, Signup, SygnavoMail, SygnavoTemplate, User

log = logging.getLogger(__name__)

PLACEHOLDERS = {
    "firma": "nazwa firmy klienta",
    "osoba": "imię i nazwisko właściciela konta klienta",
    "email": "e-mail właściciela konta klienta",
    "plan": "plan (wybrany przy rejestracji albo obecny)",
    "data_konca": "data końca okresu próbnego, np. 15.12.2026",
    "kiedy": "kiedy kończy się okres próbny: „za 3 dni” albo „jutro”",
    "dni_proby": "ile dni trwa okres próbny (14)",
    "link_aktywacji": "link do aktywacji konta (tylko w mailu z linkiem aktywacyjnym)",
    "link_planu": "strona Ustawienia → Plan i płatność w Sygnavo",
    "logowanie": "strona logowania do Sygnavo",
    "faktura": "numer faktury (w mailu z fakturą)",
    "kwota": "kwota faktury brutto, np. 170,97",
    "termin": "termin płatności faktury",
    "link_platnosci": "link do zapłaty online, gdy płatności online są włączone (inaczej pusty)",
    "sygnavo": "adres e-mail Sygnavo do kontaktu",
    "logo": "logo Sygnavo w tym miejscu maila",
}

MAIL_STATES = {"czeka": "czeka na zatwierdzenie", "do_wyslania": "w kolejce", "wyslany": "wysłany",
               "odrzucony": "nie wysłany (odrzucony)", "blad": "błąd wysyłki",
               "nieaktualny": "nie wysłany (nieaktualny)"}
REMINDERS = ("przyp3", "przyp1")

# key: (nazwa, kiedy wychodzi, domyslnie po zatwierdzeniu, mozna wymagac zatwierdzenia, temat, tresc)
SYSTEM: dict[str, tuple] = {
    "aktywacja": (
        "Link aktywacyjny", "Zaraz po wysłaniu formularza rejestracji (zawsze od razu)", False, False,
        "Sygnavo: potwierdź rejestrację firmy",
        "Dzień dobry {osoba},\n\ndziękujemy za rejestrację firmy {firma} w Sygnavo.\n\n"
        "Potwierdź adres e-mail i aktywuj konto (link działa 48 godzin):\n{link_aktywacji}\n\n"
        "Przez {dni_proby} dni korzystasz za darmo z wybranego planu, bez karty. Potem opłacasz plan "
        "albo konto przechodzi na darmowy plan Start. Dane zostają.\n\n"
        "Jeśli to nie Ty zakładałeś konto, zignoruj tę wiadomość.\n\nSygnavo\nhttps://sygnavo.com"),
    "powitanie": (
        "Powitanie po aktywacji", "Po potwierdzeniu e-maila, gdy konto już działa", True, True,
        "Witaj w Sygnavo, {firma}",
        "Dzień dobry {osoba},\n\nkonto firmy {firma} w Sygnavo działa. Logujesz się tutaj:\n{logowanie}\n"
        "Login to Twój adres e-mail: {email}.\n\n"
        "Do {data_konca} korzystasz za darmo z planu {plan}. Na start polecamy:\n"
        "1. Ustawienia: dane firmy, logo i numer konta.\n"
        "2. Kontrahenci: dodaj klientów (NIP uzupełni dane z GUS).\n"
        "3. Faktury: wystaw pierwszą fakturę i wyślij ją do KSeF.\n\n"
        "Pytania? Odpisz na tę wiadomość albo napisz na {sygnavo}.\n\nSygnavo\nhttps://sygnavo.com"),
    "przyp3": (
        "Przypomnienie 3 dni przed końcem", "3 dni przed końcem okresu próbnego", True, True,
        "Sygnavo: okres próbny kończy się {kiedy}",
        "Dzień dobry,\n\nokres próbny Sygnavo dla firmy {firma} kończy się {kiedy} ({data_konca}).\n\n"
        "Przy rejestracji wybrano plan {plan}. Żeby dalej z niego korzystać, wybierz plan w Sygnavo: "
        "Ustawienia → Plan i płatność ({link_planu}). Faktura z linkiem do zapłaty (BLIK, szybki przelew) "
        "pojawi się tam od razu. Jeśli nic nie zrobisz, konto przejdzie na darmowy plan Start. "
        "Żadne dane nie zostaną usunięte.\n\nPytania? Odpisz na tę wiadomość albo napisz na {sygnavo}.\n\nSygnavo"),
    "przyp1": (
        "Przypomnienie 1 dzień przed końcem", "1 dzień przed końcem okresu próbnego", True, True,
        "Sygnavo: okres próbny kończy się {kiedy}",
        "Dzień dobry,\n\nokres próbny Sygnavo dla firmy {firma} kończy się {kiedy} ({data_konca}).\n\n"
        "Przy rejestracji wybrano plan {plan}. Żeby dalej z niego korzystać, wybierz plan w Sygnavo: "
        "Ustawienia → Plan i płatność ({link_planu}). Faktura z linkiem do zapłaty (BLIK, szybki przelew) "
        "pojawi się tam od razu. Jeśli nic nie zrobisz, konto przejdzie na darmowy plan Start. "
        "Żadne dane nie zostaną usunięte.\n\nPytania? Odpisz na tę wiadomość albo napisz na {sygnavo}.\n\nSygnavo"),
    "koniec": (
        "Koniec okresu próbnego", "W dniu, w którym okres próbny skończył się bez opłaty", True, True,
        "Sygnavo: okres próbny się skończył",
        "Dzień dobry,\n\nokres próbny Sygnavo dla firmy {firma} skończył się {data_konca}. Konto działa dalej "
        "na darmowym planie Start, a wszystkie dane zostały.\n\n"
        "Moduły z planu {plan} wrócą od razu po wybraniu planu: Ustawienia → Plan i płatność ({link_planu}). "
        "Zapłacisz BLIK-iem albo szybkim przelewem.\n\n"
        "Pytania? Odpisz na tę wiadomość albo napisz na {sygnavo}.\n\nSygnavo"),
    "faktura": (
        "Faktura za plan lub miejsce", "Po zmianie planu albo dokupieniu miejsca (PDF faktury w załączniku)", True, True,
        "Sygnavo: faktura {faktura}",
        "Dzień dobry,\n\ndziękujemy za zamówienie w Sygnavo. W załączniku przesyłamy fakturę {faktura} "
        "na kwotę {kwota} zł brutto, termin płatności {termin}.\n\n"
        "Zapłacisz BLIK-iem albo szybkim przelewem w Ustawienia → Plan i płatność ({link_planu}). "
        "Na fakturze jest też kod QR do przelewu z aplikacji banku.\n\n"
        "Pytania? Odpisz na tę wiadomość albo napisz na {sygnavo}.\n\nSygnavo"),
}
APPROVABLE = [k for k, v in SYSTEM.items() if v[3]]


def now() -> dt.datetime:
    return dt.datetime.now(dt.UTC).replace(tzinfo=None)


def _base() -> str:
    return (config.PUBLIC_URL or "http://localhost:8000").rstrip("/")


# --- wzory -----------------------------------------------------------------------------------------


def system_row(db: Session, key: str) -> SygnavoTemplate | None:
    return db.scalar(select(SygnavoTemplate).where(SygnavoTemplate.key == key))


def system(db: Session, key: str) -> dict:
    """Wzor systemowy: zapisany przez operatora albo domyslny z kodu."""
    name, when, approve, can, subject, body = SYSTEM[key]
    row = system_row(db, key)
    if row is None:
        return {"key": key, "name": name, "when": when, "approve": approve, "can_approve": can, "subject": subject,
                "body": body, "body_html": "", "changed": False}
    return {"key": key, "name": name, "when": when, "approve": bool(row.approve) and can, "can_approve": can,
            "subject": row.subject, "body": row.body, "body_html": row.body_html, "changed": True}


def systems(db: Session) -> list[dict]:
    return [system(db, k) for k in SYSTEM]


def own_templates(db: Session) -> list[SygnavoTemplate]:
    return list(db.scalars(select(SygnavoTemplate).where(SygnavoTemplate.key.is_(None)).order_by(SygnavoTemplate.name)))


def editor_html(t: dict | SygnavoTemplate) -> str:
    html_ = t["body_html"] if isinstance(t, dict) else t.body_html
    body = t["body"] if isinstance(t, dict) else t.body
    return html_ or text_to_html(body)


def unknown_tags(text: str) -> list[str]:
    import re

    return sorted({t for t in re.findall(r"\{([a-z_]+)\}", text or "") if t not in PLACEHOLDERS})


# --- dane do znacznikow ----------------------------------------------------------------------------


def _plan_name(db: Session, key: str) -> str:
    return features.plan_names(db).get(key or "", ("", ""))[0] or "Start"


def owners(db: Session, org_id: int) -> list[User]:
    with tenancy.scope(None):
        return list(db.scalars(select(User).where(User.organisation_id == org_id, User.active.is_(True),
                                                  User.role == "wlasciciel").order_by(User.id)))


def context(db: Session, org: Organisation, person: str = "", email: str = "", **extra) -> dict:
    if not (person and email) and org.id:
        u = next(iter(owners(db, org.id)), None)
        if u is not None:
            person, email = person or u.name or "", email or u.email or ""
    when = clock.to_local(org.trial_ends_at)  # zapisane w UTC, w mailu data warszawska
    ctx = {"firma": org.name or "", "osoba": person or "", "email": email or "",
           "plan": _plan_name(db, org.chosen_plan or org.plan or ""),
           "data_konca": f"{when:%d.%m.%Y}" if when else "", "kiedy": "", "dni_proby": str(config.TRIAL_DAYS),
           "link_aktywacji": "", "link_planu": f"{_base()}/ustawienia/plan", "logowanie": f"{_base()}/login",
           "faktura": "", "kwota": "", "termin": "", "link_platnosci": "", "sygnavo": config.SYSTEM_MAIL_FROM,
           "logo": LOGO_MARK}
    ctx.update({k: v for k, v in extra.items() if v is not None})
    return ctx


def render_tpl(t: dict | SygnavoTemplate, ctx: dict) -> tuple[str, str, str]:
    """(temat, tekst, html). Szablon tekstowy ma pusty html (mail tekstowy, jak dotad)."""
    from .mail.service import html_to_text

    subject = t["subject"] if isinstance(t, dict) else t.subject
    body = t["body"] if isinstance(t, dict) else t.body
    html_src = t["body_html"] if isinstance(t, dict) else t.body_html
    subj = " ".join(render(subject, ctx).split())
    if html_src:
        h = render_html(html_src, ctx)
        return subj, html_to_text(h), h
    # "Dzien dobry ," gdy klient nie podal imienia
    text = render(body, ctx).replace(" ,\n", ",\n")
    return subj, text, ""


# --- kolejka ---------------------------------------------------------------------------------------


def queue(db: Session, kind: str, org: Organisation, to: str, subject: str, body: str, body_html: str = "",
          approve: bool = False, invoice_id: int | None = None, approved_by: str = "") -> SygnavoMail:
    m = SygnavoMail(org_ref=org.id if org is not None else None, kind=kind, to_email=to[:500], subject=subject[:300],
                    body=body, body_html=body_html, invoice_ref=invoice_id,
                    status="czeka" if approve else "do_wyslania", approved_by=approved_by)
    db.add(m)
    db.flush()
    return m


def event(db: Session, key: str, org: Organisation, invoice_id: int | None = None, **extra) -> SygnavoMail | None:
    """Mail systemowy do wlascicieli firmy klienta. Wywolujacy robi commit."""
    to = ", ".join(u.email for u in owners(db, org.id) if u.email)
    if not to:
        log.warning("Mail Sygnavo %s (organizacja %s): brak adresu wlasciciela", key, org.id)
        return None
    t = system(db, key)
    subject, body, body_html = render_tpl(t, context(db, org, **extra))
    return queue(db, key, org, to, subject, body, body_html, approve=t["approve"], invoice_id=invoice_id)


def invoice_extra(db: Session, inv) -> dict:
    """Znaczniki faktury Sygnavo (numer, kwota, termin, link do zaplaty online, gdy wlaczone)."""
    from . import calc
    from .models import Company
    from .online_pay import service as pay

    link = ""
    with tenancy.scope(None):
        company = db.get(Company, inv.company_id)
        if company is not None and pay.invoice_payable(inv) and pay.active(db, company) is not None:
            link = f"{_base()}/zaplac/{pay.ensure_link(db, invoice=inv).token}"
    return {"faktura": inv.number or "", "kwota": calc.format_money(inv.total_gross),
            "termin": f"{inv.due_date:%d.%m.%Y}" if inv.due_date else "", "link_platnosci": link}


def stale_reason(db: Session, m: SygnavoMail) -> str:
    """Przypomnienie o koncu okresu probnego, ktore stracilo sens (koniec juz minal, klient oplacil plan,
    firma usunieta). Puste = aktualne."""
    if m.kind not in REMINDERS:
        return ""
    with tenancy.scope(None):
        org = db.get(Organisation, m.org_ref or 0)
    if org is None:
        return "Tej firmy już nie ma."
    if features.free_of_charge(org):
        return "Klient bez opłat (ustawione w Panelu Sygnavo)."
    if org.trial_ends_at is None:
        return "Klient wybrał już płatny plan."
    if org.trial_ends_at <= now():
        return "Okres próbny już się skończył."
    return ""


def expire_stale(db: Session) -> int:
    """Czekajace przypomnienia, ktore stracily sens, oznacza jako nieaktualne (nie wyjda)."""
    n = 0
    for m in db.scalars(select(SygnavoMail).where(SygnavoMail.status == "czeka", SygnavoMail.kind.in_(REMINDERS))):
        why = stale_reason(db, m)
        if why:
            m.status, m.error = "nieaktualny", why
            n += 1
    return n


def _refresh_reminder(db: Session, m: SygnavoMail) -> None:
    """Przypomnienie zatwierdzone pozniej: temat i tresc liczymy na nowo ("za 2 dni" zamiast "za 3 dni")."""
    from . import signup

    with tenancy.scope(None):
        org = db.get(Organisation, m.org_ref or 0)
    if org is None or org.trial_ends_at is None:
        return
    m.subject, m.body, m.body_html = signup._trial_render(db, org, trial_left(org))


def approve(db: Session, m: SygnavoMail, who: str, subject: str | None = None, body: str | None = None,
            body_html: str | None = None) -> None:
    if m.status != "czeka":
        raise ValueError("Ten mail nie czeka już na zatwierdzenie.")
    why = stale_reason(db, m)
    if why:
        m.status, m.error, m.approved_by = "nieaktualny", why, who
        raise ValueError(f"Nie wysłaliśmy: {why} To przypomnienie jest już nieaktualne.")
    if m.kind in REMINDERS:
        same = lambda a, b: " ".join((a or "").split()) == " ".join((b or "").split())  # noqa: E731
        edited = (subject is not None and not same(subject, m.subject)) or (body is not None and not same(body, m.body))
        if not edited:
            _refresh_reminder(db, m)
            subject = body = body_html = None
    if subject is not None:
        m.subject = " ".join(subject.split())[:300] or m.subject
    if body is not None:
        m.body, m.body_html = body, body_html or ""
    m.status, m.approved_by = "do_wyslania", who


def reject(db: Session, m: SygnavoMail, who: str) -> None:
    if m.status not in ("czeka", "blad"):
        raise ValueError("Tego maila nie można już odrzucić.")
    m.status, m.approved_by = "odrzucony", who


def retry(db: Session, m: SygnavoMail) -> None:
    if m.status == "blad":
        m.status, m.error = "do_wyslania", ""


def pending(db: Session) -> list[SygnavoMail]:
    if expire_stale(db):
        db.commit()
    return list(db.scalars(select(SygnavoMail).where(SygnavoMail.status == "czeka").order_by(SygnavoMail.id)))


def history(db: Session, limit: int = 50) -> list[SygnavoMail]:
    return list(db.scalars(select(SygnavoMail).where(SygnavoMail.status != "czeka")
                           .order_by(SygnavoMail.id.desc()).limit(limit)))


def _attachment(db: Session, invoice_id: int) -> list[tuple[str, str, bytes]]:
    from .models import Invoice
    from .online_pay import service as online_pay
    from .pdf import render_invoice

    with tenancy.scope(None):
        inv = db.get(Invoice, invoice_id)
        if inv is None or inv.status != "issued":
            return []
        online_pay.ensure_pdf_link(db, inv)
        name = (inv.number or "faktura").replace("/", "-")
        return [(f"Sygnavo-{name}.pdf", "application/pdf", render_invoice(inv))]


def send_due(db: Session, acc=None) -> int:
    """Zadanie w tle: wysyla zatwierdzone maile (do 20 naraz) ze skrzynki systemowej."""
    from .mail import service as mail
    from .recovery import system_mailbox

    rows = db.scalars(select(SygnavoMail).where(SygnavoMail.status == "do_wyslania")
                      .order_by(SygnavoMail.id).limit(20)).all()
    if not rows:
        return 0
    acc = acc or system_mailbox(db)
    sent = 0
    for m in rows:
        why = stale_reason(db, m)
        if why:
            m.status, m.error = "nieaktualny", why
        elif acc is None:
            m.status, m.error = "blad", f"Brak skrzynki systemowej {config.SYSTEM_MAIL_FROM}."
        else:
            try:
                files = _attachment(db, m.invoice_ref) if m.invoice_ref else []
                mail.send(db, acc, m.to_email, m.subject, m.body, attachments=files, body_html=m.body_html)
                m.status, m.sent_at, m.error = "wyslany", now(), ""
                sent += 1
            except mail.MailError as e:
                m.status, m.error = "blad", str(e)[:500] or "Błąd wysyłki."
                log.warning("Mail Sygnavo %s nie wyszedl: %s", m.id, e)
            except Exception as e:  # noqa: BLE001 - np. PDF; mail zostaje do ponowienia w panelu
                m.status, m.error = "blad", f"Błąd: {e}"[:500]
                log.exception("Mail Sygnavo %s nie wyszedl", m.id)
        db.commit()
    return sent


def forget_org(db: Session, org_id: int) -> None:
    db.execute(delete(SygnavoMail).where(SygnavoMail.org_ref == org_id))


# --- adresaci wlasnych maili -----------------------------------------------------------------------

GROUPS = {"wybrane": "Zaznaczone firmy", "wszyscy": "Wszyscy klienci", "proba": "W okresie próbnym",
          "po_probie": "Po okresie próbnym, bez opłaty"}


def clients(db: Session) -> list[dict]:
    """Firmy klientow (z rejestracji, aktywne, nie plan wewnetrzny) z adresami wlascicieli."""
    with tenancy.scope(None):
        ids = set(db.scalars(select(Signup.organisation_id).where(Signup.organisation_id.is_not(None))))
        orgs = db.scalars(select(Organisation).where(Organisation.id.in_(ids) if ids else Organisation.id < 0,
                                                     Organisation.status == "active",
                                                     Organisation.plan != features.INTERNAL)
                          .order_by(Organisation.name)).all()
        out = []
        for o in orgs:
            emails = [u.email for u in owners(db, o.id) if u.email]
            if emails:
                out.append({"org": o, "emails": emails, "trial": features.in_trial(o),
                            "plan": features.effective_plan(o) or o.plan,
                            "after_trial": bool(o.trial_ends_at and o.trial_ends_at <= now() and o.plan == "start")})
        return out


def select_clients(db: Session, group: str, ids: list[int], plan: str = "") -> list[dict]:
    rows = clients(db)
    if group == "wszyscy":
        return rows
    if group == "proba":
        return [r for r in rows if r["trial"]]
    if group == "po_probie":
        return [r for r in rows if r["after_trial"]]
    if group.startswith("plan:"):
        return [r for r in rows if r["plan"] == group[5:]]
    want = set(ids)
    return [r for r in rows if r["org"].id in want]


def send_own(db: Session, t: dict, targets: list[dict], who: str) -> int:
    """Wlasny mail do wybranych firm: kazda dostaje swoja wersje (znaczniki), od razu w kolejce."""
    n = 0
    for r in targets:
        subject, body, body_html = render_tpl(t, context(db, r["org"]))
        queue(db, "wlasny", r["org"], ", ".join(r["emails"]), subject, body, body_html, approved_by=who)
        n += 1
    return n


def sample_org(db: Session) -> Organisation:
    plans = [p["key"] for p in features.load_plans(db)]
    key = "firma" if "firma" in plans else (plans[0] if plans else "start")
    return Organisation(name="Przykładowa Firma sp. z o.o.", plan="start", chosen_plan=key, billing_period="miesiac",
                        trial_ends_at=now() + dt.timedelta(days=3))


def sample_context(db: Session, key: str = "") -> dict:
    org = sample_org(db)
    days = 1 if key == "przyp1" else 3
    if key in ("powitanie", "aktywacja", ""):
        days = config.TRIAL_DAYS
    org.trial_ends_at = now() + dt.timedelta(days=days) if key != "koniec" else now()
    return context(db, org, person="Jan Kowalski", email="jan.kowalski@example.com",
                   kiedy="jutro" if days == 1 else f"za {days} dni",
                   link_aktywacji=f"{_base()}/rejestracja/potwierdz/przyklad", faktura="FV/12/2026/001",
                   kwota="170,97", termin=f"{(clock.today_local() + dt.timedelta(days=7)):%d.%m.%Y}")


def trial_left(org: Organisation) -> int:
    return max(1, math.ceil((org.trial_ends_at - now()).total_seconds() / 86400))


def samples(db: Session) -> list[dict]:
    """Wszystkie maile do klienta (wzory z Panelu Sygnavo) na przykladowej firmie, w kolejnosci."""
    out = []
    for t in systems(db):
        subject, body, body_html = render_tpl(t, sample_context(db, t["key"]))
        out.append({"who": "Klient", "when": t["when"], "subject": subject, "body": body, "html": body_html,
                    "approve": t["approve"], "key": t["key"]})
    return out
