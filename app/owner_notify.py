"""Powiadomienia e-mail dla wlasciciela Sygnavo (operatora platformy) o klientach abonamentu.

Zdarzenia: nowa firma z rejestracji, zmiana planu, dokupione miejsce, koniec okresu probnego bez oplaty.
Kazde powiadomienie najpierw trafia do kolejki (tabela sygnavo_notices), a wysyla je zadanie w tle "account-mail"
ze skrzynki systemowej (SYSTEM_MAIL_FROM). Adresy: Panel Sygnavo -> Powiadomienia (zapis w bazie), a bez zapisu
lista z SYGNAVO_POWIADOMIENIA / SYSTEM_MAIL_FROM. To dane operatora, nie klienta: tabela nie nalezy do
zadnej organizacji, a klient jej nie widzi.
"""
from __future__ import annotations

import datetime as dt
import logging
import re

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from . import clock, config, features
from .models import AppSetting, Company, Organisation, SygnavoNotice, User

log = logging.getLogger(__name__)

SETTING = "sygnavo_powiadomienia"
TRIAL_END_LOOKBACK = dt.timedelta(days=7)  # starszych koncow okresu probnego nie zglaszamy (np. po wdrozeniu)
_EMAIL = re.compile(r"^[^@\s,;]+@[^@\s,;]+\.[^@\s,;]+$")


def now() -> dt.datetime:
    return dt.datetime.now(dt.UTC).replace(tzinfo=None)


# --- adresy ----------------------------------------------------------------------------------------


def parse(text: str) -> list[str]:
    """"a@x.pl, b@y.com" -> lista adresow bez powtorzen. Zly adres -> ValueError."""
    out: list[str] = []
    for a in re.split(r"[\s,;]+", (text or "").strip().lower()):
        if not a:
            continue
        if not _EMAIL.match(a):
            raise ValueError(f"To nie wygląda na adres e-mail: {a}")
        if a not in out:
            out.append(a)
    return out


def recipients(db: Session) -> list[str]:
    row = db.get(AppSetting, SETTING)
    if row is not None:
        return [a for a in row.value.split(",") if a]
    return [a for a in config.OWNER_NOTIFY_EMAILS if a != "nie"]


def save_recipients(db: Session, emails: list[str]) -> None:
    row = db.get(AppSetting, SETTING) or AppSetting(key=SETTING)
    row.value = ",".join(emails)
    db.add(row)


# --- tresci ----------------------------------------------------------------------------------------


def _panel(org_id: int | None) -> str:
    base = (config.PUBLIC_URL or "").rstrip("/")
    path = f"/operator?org={org_id}#org-{org_id}" if org_id else "/operator"
    return f"{base}{path}" if base else path


def _plan(db: Session, key: str) -> str:
    return features.plan_names(db).get(key or "", (key or "Start", ""))[0] or "Start"


def _footer(org_id: int | None) -> str:
    return (f"\n\nPanel Sygnavo: {_panel(org_id)}\n\n"
            "To automatyczne powiadomienie dla właściciela Sygnavo. Klient go nie dostaje.")


def _zl(amount) -> str:
    from decimal import Decimal

    try:
        return f"{Decimal(str(amount)):,.2f}".replace(",", " ").replace(".", ",") + " zł"
    except Exception:  # noqa: BLE001 - tylko tekst powiadomienia
        return f"{amount} zł"


def _owner(db: Session, org_id: int) -> User | None:
    return db.scalar(select(User).where(User.organisation_id == org_id, User.role == "wlasciciel")
                     .order_by(User.id))


def signup_text(db: Session, org: Organisation, company: Company, person: str, email: str) -> tuple[str, str]:
    addr = ", ".join(x for x in (company.street, f"{company.postal_code} {company.city}".strip()) if x)
    period = "rocznie" if org.billing_period == "rok" else "miesięcznie"
    until = f"{clock.to_local(org.trial_ends_at):%d.%m.%Y}" if org.trial_ends_at else "-"
    body = (f"Nowa firma założyła konto w Sygnavo.\n\n"
            f"Firma: {company.name}\nNIP: {company.nip or '-'}\nAdres: {addr or '-'}\n"
            f"Osoba: {person or '-'}\nE-mail: {email}\n\n"
            f"Wybrany plan: {_plan(db, org.chosen_plan)} ({period})\nOkres próbny do: {until}\n\n"
            "Umowa z klientem jest już w firmie sprzedającej Sygnavo (zakładka Umowy, marka Sygnavo), "
            "bez fakturowania. Fakturę klient dostanie dopiero, gdy sam wybierze płatny plan w ustawieniach."
            + _footer(org.id))
    return f"Sygnavo: nowa firma – {company.name}", body


def plan_text(db: Session, org: Organisation, old: str, new: str, users: int, amount, number: str,
              who: str) -> tuple[str, str]:
    period = "rocznie" if org.billing_period == "rok" else "miesięcznie"
    body = (f"Klient zmienił plan w Sygnavo.\n\n"
            f"Firma: {org.name}\nKto zmienił: {who}\n"
            f"Plan: {_plan(db, old)} → {_plan(db, new)} ({period})\nLiczba osób: {users}\n"
            f"Faktura: {number or '-'}, {_zl(amount)} netto (klient ma ją też w Ustawienia → Plan i płatność, z linkiem do zapłaty)"
            + _footer(org.id))
    return f"Sygnavo: {org.name} przechodzi na plan {_plan(db, new)}", body


def pack_text(org: Organisation, label: str, amount, number: str, who: str) -> tuple[str, str]:
    body = (f"Klient dokupił miejsce na dane w Sygnavo.\n\n"
            f"Firma: {org.name}\nKto kupił: {who}\nPakiet: +{label}\n"
            f"Faktura: {number or '-'}, {_zl(amount)} netto (klient ma ją też w Ustawienia → Plan i płatność)" + _footer(org.id))
    return f"Sygnavo: {org.name} dokupuje miejsce +{label}", body


def addon_text(org: Organisation, label: str, amount, number: str, who: str) -> tuple[str, str]:
    body = (f"Klient kupił moduł dodatkowy w Sygnavo.\n\n"
            f"Firma: {org.name}\nKto kupił: {who}\nModuł: {label}\n"
            f"Faktura: {number or '-'}, {_zl(amount)} netto (klient ma ją też w Ustawienia → Plan i płatność)" + _footer(org.id))
    return f"Sygnavo: {org.name} kupuje moduł {label}", body


def on_addon(db: Session, org: Organisation, label: str, amount, number: str, who: str, client_mail=None) -> None:
    queue(db, "dodatek", *addon_text(org, label, amount, number, who), org_ref=org.id, client_mail=client_mail)


def trial_end_text(db: Session, org: Organisation, email: str) -> tuple[str, str]:
    when = f"{clock.to_local(org.trial_ends_at):%d.%m.%Y}" if org.trial_ends_at else "-"
    body = (f"Okres próbny się skończył, a klient nie wybrał płatnego planu.\n\n"
            f"Firma: {org.name}\nE-mail właściciela: {email or '-'}\n"
            f"Plan w okresie próbnym: {_plan(db, org.chosen_plan)}\nKoniec okresu próbnego: {when}\n\n"
            "Konto przeszło na darmowy plan Start. Dane klienta zostają. Klient dostał wcześniej przypomnienia "
            "3 dni i 1 dzień przed końcem. To dobry moment, żeby do niego zadzwonić." + _footer(org.id))
    return f"Sygnavo: koniec okresu próbnego – {org.name}", body


# --- kolejka ---------------------------------------------------------------------------------------


def client_note(m) -> str:
    """Zdanie o mailu do klienta (app/sygnavo_mails.py): czeka na zatwierdzenie albo poszedl."""
    if m is None:
        return ""
    if m.status == "czeka":
        base = (config.PUBLIC_URL or "").rstrip("/")
        return f"Mail do klienta „{m.subject}” czeka na Twoje zatwierdzenie: {base}/operator/maile"
    return f"Klient dostaje mail „{m.subject}”."


def queue(db: Session, kind: str, subject: str, body: str, org_ref: int | None = None,
          client_mail=None) -> SygnavoNotice:
    """Dopisuje powiadomienie do kolejki. Wywolujacy robi commit; wysyla zadanie w tle."""
    note = client_note(client_mail)
    if note:
        body = body.replace("\n\nPanel Sygnavo:", f"\n\n{note}\n\nPanel Sygnavo:", 1)
    n = SygnavoNotice(kind=kind, subject=subject[:300], body=body, org_ref=org_ref)
    db.add(n)
    return n


def on_signup(db: Session, org: Organisation, company: Company, person: str, email: str, client_mail=None) -> None:
    queue(db, "rejestracja", *signup_text(db, org, company, person, email), org_ref=org.id, client_mail=client_mail)


def on_plan_change(db: Session, org: Organisation, old: str, users: int, amount, number: str, who: str,
                   client_mail=None) -> None:
    queue(db, "zmiana_planu", *plan_text(db, org, old, org.plan, users, amount, number, who), org_ref=org.id,
          client_mail=client_mail)


def on_pack(db: Session, org: Organisation, label: str, amount, number: str, who: str, client_mail=None) -> None:
    queue(db, "miejsce", *pack_text(org, label, amount, number, who), org_ref=org.id, client_mail=client_mail)


def reminder_text(org: Organisation, days: int, email: str) -> tuple[str, str]:
    left = "jutro" if days <= 1 else f"za {days} dni"
    when = f"{clock.to_local(org.trial_ends_at):%d.%m.%Y}" if org.trial_ends_at else "-"
    body = (f"Klientowi kończy się okres próbny {left} ({when}). Przypomnienie dla niego jest gotowe.\n\n"
            f"Firma: {org.name}\nE-mail właściciela: {email or '-'}" + _footer(org.id))
    return f"Sygnavo: przypomnienie dla {org.name} czeka na Ciebie", body


def on_reminder(db: Session, org: Organisation, days: int, client_mail=None) -> None:
    owner = _owner(db, org.id)
    queue(db, "przypomnienie", *reminder_text(org, days, owner.email if owner else ""), org_ref=org.id,
          client_mail=client_mail)


def trial_ends(db: Session) -> int:
    """Organizacje, ktorym wlasnie skonczyl sie okres probny (bez zmiany planu): jedno powiadomienie na firme."""
    t = now()
    n = 0
    orgs = db.scalars(select(Organisation).where(Organisation.trial_ends_at.is_not(None),
                                                 Organisation.trial_ends_at <= t,
                                                 Organisation.trial_ends_at > t - TRIAL_END_LOOKBACK,
                                                 Organisation.status == "active")).all()
    for org in orgs:
        done = {x for x in (org.trial_reminded or "").split(",") if x}
        if "koniec" in done:
            continue
        owner = _owner(db, org.id)
        from . import sygnavo_mails

        m = sygnavo_mails.event(db, "koniec", org)
        queue(db, "koniec_probny", *trial_end_text(db, org, owner.email if owner else ""), org_ref=org.id,
              client_mail=m)
        org.trial_reminded = ",".join(sorted(done | {"koniec"}))
        n += 1
    if n:
        db.commit()
    return n


def reply_to(n: SygnavoNotice) -> str:
    """Wiadomosc z formularza na sygnavo.com (app/site_contact.py): "Odpowiedz" idzie do nadawcy. Adres jest
    w tresci w linii "E-mail: ..." (bez osobnej kolumny w tabeli)."""
    if n.kind != "kontakt":
        return ""
    m = re.search(r"^E-mail: (\S+@\S+)$", n.body or "", re.M)
    return m.group(1) if m else ""


def send_pending(db: Session) -> int:
    """Zadanie w tle (account-mail): wysyla zalegle powiadomienia ze skrzynki systemowej."""
    from .mail import service as mail
    from .recovery import system_mailbox

    trial_ends(db)
    rows = db.scalars(select(SygnavoNotice).where(SygnavoNotice.sent_at.is_(None), SygnavoNotice.error == "")
                      .order_by(SygnavoNotice.id).limit(20)).all()
    if not rows:
        return 0
    to = recipients(db)
    acc = system_mailbox(db)
    sent = 0
    for n in rows:
        if not to:
            n.error = "Brak adresów (Panel Sygnavo → Powiadomienia)."
        elif acc is None:
            n.error = f"Brak skrzynki systemowej {config.SYSTEM_MAIL_FROM}."
        else:
            try:
                mail.send(db, acc, ", ".join(to), n.subject, n.body, reply_to=reply_to(n))
                n.sent_at = now()
                sent += 1
            except mail.MailError as e:
                n.error = str(e)[:500] or "Błąd wysyłki."
                log.warning("Powiadomienie Sygnavo %s nie wyszlo: %s", n.id, e)
        db.commit()
    return sent


def retry(db: Session, notice_id: int) -> None:
    n = db.get(SygnavoNotice, notice_id)
    if n is not None and n.sent_at is None:
        n.error = ""


def forget_org(db: Session, org_id: int) -> None:
    """Przy calkowitym usunieciu firmy (np. testowej) usuwamy tez jej powiadomienia."""
    db.execute(delete(SygnavoNotice).where(SygnavoNotice.org_ref == org_id))


def recent(db: Session, limit: int = 30) -> list[SygnavoNotice]:
    return list(db.scalars(select(SygnavoNotice).order_by(SygnavoNotice.id.desc()).limit(limit)))


# --- podglad i powiadomienia testowe ---------------------------------------------------------------


def _sample(db: Session) -> tuple[Organisation, Company]:
    t = now()
    plans = [p["key"] for p in features.load_plans(db)]
    key = "firma" if "firma" in plans else (plans[0] if plans else "start")
    org = Organisation(name="Przykładowa Firma sp. z o.o.", plan=key, chosen_plan=key, billing_period="miesiac",
                       trial_ends_at=t + dt.timedelta(days=config.TRIAL_DAYS))
    company = Company(name="Przykładowa Firma sp. z o.o.", nip="1234563218", street="ul. Testowa 1",
                      postal_code="00-001", city="Warszawa")
    return org, company


def samples(db: Session) -> list[dict]:
    """Wszystkie wzory maili (dla wlasciciela i dla klienta) na przykladowej firmie, do podgladu."""
    org, company = _sample(db)
    person, email = "Jan Kowalski", "jan.kowalski@example.com"
    out = []
    s, b = signup_text(db, org, company, person, email)
    out.append({"who": "Ty", "when": "Klient potwierdził e-mail i konto powstało", "subject": s, "body": b})
    s, b = plan_text(db, org, "start", org.chosen_plan, 3, "267.00", "2026/12/001", email)
    out.append({"who": "Ty", "when": "Klient wybrał wyższy plan w ustawieniach", "subject": s, "body": b})
    s, b = pack_text(org, "10 GB", "9.00", "2026/12/002", email)
    out.append({"who": "Ty", "when": "Klient dokupił miejsce na dane", "subject": s, "body": b})
    ended = Organisation(name=org.name, chosen_plan=org.chosen_plan, trial_ends_at=now())
    s, b = trial_end_text(db, ended, email)
    out.append({"who": "Ty", "when": "Skończył się okres próbny, klient nie zapłacił", "subject": s, "body": b})
    from . import sygnavo_mails

    out += sygnavo_mails.samples(db)
    return out


def queue_tests(db: Session) -> int:
    """Powiadomienia testowe [TEST] dla wlasciciela (wszystkie rodzaje), wysylane jak prawdziwe."""
    n = 0
    for x in samples(db):
        if x["who"] != "Ty":
            continue
        queue(db, "test", "[TEST] " + x["subject"], "To jest powiadomienie testowe.\n\n" + x["body"])
        n += 1
    return n
