"""Modul "Apartamenty" (wlasciciel 5.12.2026): wynajem apartamentow na doby i sprzatanie.

Platny dodatek (FEATURE, optin): APT_FIRST zl netto miesiecznie za pierwszy apartament i APT_NEXT za kazdy kolejny
(decyzja wlasciciela 5.12.2026, wariant B). Konta "Sprzatanie" nie placa ceny planu (app/plan_change.py).

- Rezerwacja zajmuje noce od date_from (przyjazd) do date_to (wyjazd, bez tej nocy). W jednym apartamencie dwie
  aktywne rezerwacje nie moga miec wspolnej nocy; wyjazd i przyjazd tego samego dnia sa w porzadku.
- Cena: kazda noc z sezonu (najpierw sezon apartamentu, potem sezon dla wszystkich), inaczej cena weekendowa
  (noc z piatku na sobote i z soboty na niedziele), inaczej cena podstawowa; plus doplata za osoby ponad
  wliczone, minus rabat za dlugi pobyt, plus sprzatanie. Oplata miejscowa jest osobno (do pobrania od goscia).
- Kazda aktywna rezerwacja ma jedno sprzatanie w dniu wyjazdu (sync_cleaning). Odwolanie usuwa sprzatanie,
  ktorego nikt jeszcze nie zaczal.
"""
from __future__ import annotations

import datetime as dt
import json
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from . import clock
from .models import (CLEANING_STATUSES, RESERVATION_STATUSES, Apartment, ApartmentSeason, CleaningTask, Company,
                     Reservation, User)

FEATURE = "apartamenty"
APT_FIRST = Decimal("99")
APT_NEXT = Decimal("39")
CLEANER_ROLE = "sprzatanie"

# Rezerwacje, ktore zajmuja apartament (odwolana i "nie przyjechal" go zwalniaja).
ACTIVE = ("tentative", "confirmed", "checked_in", "checked_out")
SOURCES_ORDER = ("telefon", "mail", "strona", "booking", "airbnb", "inne")
DEFAULT_CHECKLIST = "Pościel i ręczniki wymienione\nŁazienka umyta\nKuchnia i naczynia czyste\nPodłogi odkurzone i umyte\n" \
                    "Śmieci wyniesione\nKawa, herbata, papier toaletowy uzupełnione\nKlucze / kod sprawdzone"
VAT_RATES = ("8", "23", "zw")
COLORS = ("#2563eb", "#059669", "#d97706", "#dc2626", "#7c3aed", "#0891b2", "#db2777", "#4b5563")
DAYS_SHORT = ("pn", "wt", "śr", "cz", "pt", "sb", "nd")
DAYS_FULL = ("poniedziałek", "wtorek", "środa", "czwartek", "piątek", "sobota", "niedziela")
MONTHS = ("styczeń", "luty", "marzec", "kwiecień", "maj", "czerwiec", "lipiec", "sierpień", "wrzesień",
          "październik", "listopad", "grudzień")
MAX_NIGHTS = 365
MAX_FILE = 10 * 1024 * 1024
CENT = Decimal("0.01")


class ApartmentError(ValueError):
    pass


def today() -> dt.date:
    return clock.today_local()


def now() -> dt.datetime:
    return clock.now_local().replace(microsecond=0)


def money(v) -> Decimal | None:
    """Kwota z formularza: "1 234,50" -> Decimal; puste -> None; zle -> ApartmentError."""
    s = str(v or "").replace("\xa0", "").replace(" ", "").replace("zł", "").replace(",", ".").strip()
    if not s:
        return None
    try:
        d = Decimal(s)
    except Exception:  # noqa: BLE001
        raise ApartmentError(f"Nieprawidłowa kwota: {v}") from None
    if d < 0 or d > Decimal("10000000"):
        raise ApartmentError(f"Nieprawidłowa kwota: {v}")
    return d.quantize(CENT, ROUND_HALF_UP)


def to_int(v, default: int, lo: int = 0, hi: int = 10000) -> int:
    try:
        n = int(str(v).strip())
    except (TypeError, ValueError):
        return default
    return min(max(n, lo), hi)


def parse_date(v, label: str) -> dt.date:
    try:
        return dt.date.fromisoformat(str(v or "").strip())
    except ValueError:
        raise ApartmentError(f"Podaj {label}.") from None


def hhmm(v, default: str) -> str:
    try:
        return dt.time.fromisoformat(str(v or "").strip()).strftime("%H:%M")
    except ValueError:
        return default


# ---------------------------------------------------------------- apartamenty

def apartments(db: Session, company_id: int, active_only: bool = True) -> list[Apartment]:
    q = select(Apartment).where(Apartment.company_id == company_id)
    if active_only:
        q = q.where(Apartment.active.is_(True))
    return list(db.scalars(q.order_by(Apartment.position, Apartment.name, Apartment.id)))


def own_apartment(db: Session, company_id: int, aid) -> Apartment | None:
    try:
        a = db.get(Apartment, int(aid))
    except (TypeError, ValueError):
        return None
    return a if a is not None and a.company_id == company_id else None


def org_apartment_count(db: Session, org_id: int) -> int:
    """Aktywne apartamenty we wszystkich firmach organizacji (do abonamentu)."""
    from . import tenancy

    with tenancy.scope(None):
        return db.scalar(select(func.count(Apartment.id)).join(Company, Company.id == Apartment.company_id)
                         .where(Company.organisation_id == org_id, Apartment.active.is_(True))) or 0


def monthly_price(n: int) -> Decimal:
    """Cena modulu za miesiac: pierwszy apartament APT_FIRST, kazdy kolejny APT_NEXT; 0 apartamentow = 0."""
    return Decimal("0") if n <= 0 else APT_FIRST + APT_NEXT * (n - 1)


def cleaners(db: Session, org_id: int | None) -> list[User]:
    """Konta "Sprzatanie" organizacji (aktywne)."""
    return list(db.scalars(select(User).where(User.organisation_id == (org_id or 0), User.role == CLEANER_ROLE,
                                              User.active.is_(True)).order_by(User.name, User.login)))


def apply_apartment_form(a: Apartment, form, cleaner_ids: set[int], owner_ok) -> None:
    name = " ".join((form.get("name") or "").split())[:120]
    if not name:
        raise ApartmentError("Podaj nazwę apartamentu.")
    a.name = name
    a.address = " ".join((form.get("address") or "").split())[:300]
    a.max_guests = to_int(form.get("max_guests"), 2, 1, 50)
    a.beds = (form.get("beds") or "").strip()[:120]
    a.description = (form.get("description") or "").strip()[:5000]
    color = (form.get("color") or "").strip()
    a.color = color if len(color) in (4, 7) and color.startswith("#") else (a.color or COLORS[0])
    a.cwton = " ".join((form.get("cwton") or "").split())[:40]
    a.checkin_time = hhmm(form.get("checkin_time"), "15:00")
    a.checkout_time = hhmm(form.get("checkout_time"), "11:00")
    a.access_info = (form.get("access_info") or "").strip()[:5000]
    a.base_price = money(form.get("base_price"))
    a.weekend_price = money(form.get("weekend_price"))
    a.min_nights = to_int(form.get("min_nights"), 1, 1, 60)
    a.cleaning_fee = money(form.get("cleaning_fee"))
    a.included_guests = to_int(form.get("included_guests"), a.max_guests, 1, 50)
    a.extra_guest_fee = money(form.get("extra_guest_fee"))
    a.long_stay_nights = to_int(form.get("long_stay_nights"), 0, 0, 365)
    a.long_stay_pct = to_int(form.get("long_stay_pct"), 0, 0, 90)
    a.local_fee = money(form.get("local_fee"))
    vat = (form.get("vat_rate") or "8").strip()
    a.vat_rate = vat if vat in VAT_RATES else "8"
    cid = to_int(form.get("cleaner_user_id"), 0)
    a.cleaner_user_id = cid if cid in cleaner_ids else None
    oid = to_int(form.get("owner_contractor_id"), 0)
    a.owner_contractor_id = oid if oid and owner_ok(oid) else None
    a.checklist = "\n".join(ln.strip()[:200] for ln in (form.get("checklist") or "").splitlines() if ln.strip())[:5000]
    a.active = form.get("active", "1") not in ("0", "")


# ---------------------------------------------------------------- ceny

def seasons(db: Session, company_id: int, apartment_id: int | None = None) -> list[ApartmentSeason]:
    q = select(ApartmentSeason).where(ApartmentSeason.company_id == company_id)
    if apartment_id is not None:
        q = q.where(or_(ApartmentSeason.apartment_id == apartment_id, ApartmentSeason.apartment_id.is_(None)))
    return list(db.scalars(q.order_by(ApartmentSeason.date_from, ApartmentSeason.id)))


def nights_word(n: int) -> str:
    """1 noc, 2 noce, 5 nocy (jak w kalendarzu)."""
    return f"{n} " + ("noc" if n == 1 else "noce" if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14 else "nocy")


def night_price(a: Apartment, night: dt.date, ss: list[ApartmentSeason]) -> tuple[Decimal | None, str]:
    """Cena jednej nocy i skad pochodzi (nazwa sezonu, "weekend", "cena podstawowa")."""
    for own in (True, False):
        for s in ss:
            if (s.apartment_id == a.id) == own and (own or s.apartment_id is None) and s.date_from <= night <= s.date_to:
                return s.price, (s.name or "sezon")
    if a.weekend_price is not None and night.weekday() in (4, 5):
        return a.weekend_price, "weekend"
    return a.base_price, "cena podstawowa"


def quote(db: Session, a: Apartment, date_from: dt.date, date_to: dt.date, guests: int) -> dict:
    """Wycena pobytu: {nights, lines:[(opis, kwota)], total, missing, min_nights, local_fee}. Kwoty brutto."""
    nights = (date_to - date_from).days
    out = {"nights": max(0, nights), "lines": [], "total": None, "missing": False, "min_nights": a.min_nights,
           "local_fee": None, "warnings": []}
    if nights <= 0:
        return out
    ss = seasons(db, a.company_id, a.id)
    groups: dict[tuple[Decimal, str], int] = {}
    min_n = a.min_nights or 1
    accommodation = Decimal("0")
    for i in range(nights):
        night = date_from + dt.timedelta(days=i)
        price, label = night_price(a, night, ss)
        for s in ss:
            if s.date_from <= night <= s.date_to and s.min_nights and (s.apartment_id in (None, a.id)):
                min_n = max(min_n, s.min_nights)
        if price is None:
            out["missing"] = True
            continue
        groups[(price, label)] = groups.get((price, label), 0) + 1
        accommodation += price
    for (price, label), n in groups.items():
        out["lines"].append((f"{n} × {price:.2f} zł ({label})".replace(".", ","), price * n))
    extra = max(0, guests - (a.included_guests or a.max_guests or 1))
    if extra and a.extra_guest_fee:
        v = (a.extra_guest_fee * extra * nights).quantize(CENT)
        out["lines"].append((f"Dodatkowe osoby: {extra} os. × {nights_word(nights)}", v))
        accommodation += v
    if a.long_stay_nights and a.long_stay_pct and nights >= a.long_stay_nights:
        v = -(accommodation * a.long_stay_pct / 100).quantize(CENT, ROUND_HALF_UP)
        out["lines"].append((f"Rabat za pobyt od {a.long_stay_nights} nocy: {a.long_stay_pct}%", v))
        accommodation += v
    total = accommodation
    if a.cleaning_fee:
        out["lines"].append(("Sprzątanie końcowe", a.cleaning_fee))
        total += a.cleaning_fee
    out["total"] = None if out["missing"] else total.quantize(CENT)
    out["min_nights"] = min_n
    if nights < min_n:
        out["warnings"].append(f"Minimalny pobyt w tym terminie to {min_n} nocy.")
    if guests > (a.max_guests or 1):
        out["warnings"].append(f"Apartament przyjmuje najwyżej {a.max_guests} osób.")
    if a.local_fee:
        out["local_fee"] = (a.local_fee * guests * nights).quantize(CENT)
    if out["missing"]:
        out["warnings"].append("Brak ceny za część nocy: uzupełnij cenę podstawową apartamentu albo wpisz kwotę ręcznie.")
    return out


def apply_season_form(db: Session, s: ApartmentSeason, form, company_id: int) -> None:
    s.name = " ".join((form.get("name") or "").split())[:120]
    s.date_from = parse_date(form.get("date_from"), "początek sezonu")
    s.date_to = parse_date(form.get("date_to"), "koniec sezonu")
    if s.date_to < s.date_from:
        raise ApartmentError("Koniec sezonu jest przed jego początkiem.")
    price = money(form.get("price"))
    if price is None:
        raise ApartmentError("Podaj cenę za noc w sezonie.")
    s.price = price
    s.min_nights = to_int(form.get("min_nights"), 0, 0, 60)
    aid = to_int(form.get("apartment_id"), 0)
    s.apartment_id = aid if aid and own_apartment(db, company_id, aid) else None


# ---------------------------------------------------------------- rezerwacje

def own_reservation(db: Session, company_id: int, rid) -> Reservation | None:
    try:
        r = db.get(Reservation, int(rid))
    except (TypeError, ValueError):
        return None
    return r if r is not None and r.company_id == company_id else None


def overlapping(db: Session, r: Reservation) -> Reservation | None:
    """Inna aktywna rezerwacja tego apartamentu, ktora ma wspolna noc z r."""
    if r.status not in ACTIVE:
        return None
    return db.scalar(select(Reservation).where(
        Reservation.company_id == r.company_id, Reservation.apartment_id == r.apartment_id,
        Reservation.status.in_(ACTIVE), Reservation.id != (r.id or 0),
        Reservation.date_from < r.date_to, Reservation.date_to > r.date_from).order_by(Reservation.date_from).limit(1))


def conflict_message(other: Reservation) -> str:
    return (f"Termin zajęty: {other.apartment.name} ma rezerwację „{other.guest_label}” "
            f"{other.date_from:%d.%m}–{other.date_to:%d.%m.%Y}. Zmień daty albo apartament.")


def apply_reservation_form(db: Session, r: Reservation, form, company_id: int, contractor_ok) -> list[str]:
    """Zapis pol z formularza. Zwraca ostrzezenia (minimalny pobyt, liczba osob); bledy jako ApartmentError."""
    a = own_apartment(db, company_id, form.get("apartment_id"))
    if a is None:
        raise ApartmentError("Wybierz apartament.")
    r.apartment_id, r.apartment = a.id, a
    r.date_from = parse_date(form.get("date_from"), "dzień przyjazdu")
    r.date_to = parse_date(form.get("date_to"), "dzień wyjazdu")
    if r.date_to <= r.date_from:
        raise ApartmentError("Wyjazd musi być co najmniej dzień po przyjeździe.")
    if (r.date_to - r.date_from).days > MAX_NIGHTS:
        raise ApartmentError(f"Rezerwacja może mieć najwyżej {MAX_NIGHTS} nocy.")
    r.guests = to_int(form.get("guests"), 2, 1, 50)
    cid = to_int(form.get("contractor_id"), 0)
    r.contractor_id = cid if cid and contractor_ok(cid) else None
    status = form.get("status") or r.status or "confirmed"
    r.status = status if status in RESERVATION_STATUSES else "confirmed"
    src = form.get("source") or "telefon"
    r.source = src if src in SOURCES_ORDER else "inne"
    r.notes = (form.get("notes") or "").strip()[:5000]
    q = quote(db, a, r.date_from, r.date_to, r.guests)
    typed = money(form.get("price_total"))
    r.price_total = typed if typed is not None else q["total"]
    r.deposit = money(form.get("deposit"))
    paid = money(form.get("paid"))
    r.paid = paid if paid is not None else Decimal("0")
    r.security_deposit = money(form.get("security_deposit"))
    return q["warnings"]


def in_range(db: Session, company_id: int, start: dt.date, end: dt.date, with_cancelled: bool = False) -> list[Reservation]:
    """Rezerwacje, ktore maja choc jedna noc (albo wyjazd) w [start, end)."""
    q = select(Reservation).where(Reservation.company_id == company_id, Reservation.date_from < end,
                                  Reservation.date_to >= start)
    if not with_cancelled:
        q = q.where(Reservation.status.in_(ACTIVE))
    return list(db.scalars(q.order_by(Reservation.date_from, Reservation.id)))


def timeline(db: Session, company_id: int, start: dt.date, days: int = 14) -> dict:
    """Kalendarz: apartamenty w wierszach, dni w kolumnach. Pasek rezerwacji od polowy dnia przyjazdu do polowy
    dnia wyjazdu (dwie kolumny siatki na dzien), przyciety do widocznego okresu."""
    end = start + dt.timedelta(days=days)
    apts = apartments(db, company_id)
    rows = in_range(db, company_id, start, end)
    tasks = {t.reservation_id: t for t in db.scalars(select(CleaningTask).where(
        CleaningTask.company_id == company_id, CleaningTask.reservation_id.in_([r.id for r in rows] or [0])))}
    t0 = today()
    lanes = []
    for a in apts:
        bars = []
        for r in rows:
            if r.apartment_id != a.id:
                continue
            s = max(0, (r.date_from - start).days)
            e = min(days, (r.date_to - start).days)
            # Dzien i zajmuje linie siatki 2+2i .. 4+2i (kolumna 1 = nazwy); polowa dnia = linia 3+2i.
            c_from = 3 + 2 * s if r.date_from >= start else 2
            c_to = 3 + 2 * e if r.date_to < end else 2 + 2 * days
            if c_to <= c_from:
                continue
            bars.append({"r": r, "c1": c_from, "c2": c_to, "cut_l": r.date_from < start, "cut_r": r.date_to >= end,
                         "task": tasks.get(r.id)})
        lanes.append({"a": a, "bars": bars})
    dlist = [start + dt.timedelta(days=i) for i in range(days)]
    return {"start": start, "end": end, "days": dlist, "lanes": lanes, "today": t0, "n": days,
            "prev": start - dt.timedelta(days=days), "next": end,
            "title": f"{start:%d.%m} – {(end - dt.timedelta(days=1)):%d.%m.%Y}"}


def day_lists(db: Session, company_id: int, day: dt.date) -> dict:
    """Na telefon i na gore kalendarza: kto dzis przyjezdza, kto wyjezdza, kto mieszka; sprzatania dnia."""
    rows = in_range(db, company_id, day, day + dt.timedelta(days=1))
    arr = [r for r in rows if r.date_from == day]
    dep = [r for r in rows if r.date_to == day]
    stay = [r for r in rows if r.date_from < day < r.date_to]
    return {"day": day, "arrivals": arr, "departures": dep, "staying": stay,
            "cleaning": board(db, company_id, day)}


def invoice_items(r: Reservation) -> list[dict]:
    """Pozycje faktury z rezerwacji (ceny brutto): nocleg i sprzatanie; razem = cena rezerwacji."""
    a = r.apartment
    total = r.price_total or Decimal("0")
    fee = a.cleaning_fee if a.cleaning_fee and a.cleaning_fee < total else Decimal("0")
    unit = "usł."
    name = f"Usługa noclegowa – {a.name}, {r.date_from:%d.%m}–{r.date_to:%d.%m.%Y} ({r.nights} " \
           f"{'noc' if r.nights == 1 else ('noce' if 2 <= r.nights % 10 <= 4 and not 12 <= r.nights % 100 <= 14 else 'nocy')}" \
           f", {r.guests} {'osoba' if r.guests == 1 else ('osoby' if 2 <= r.guests % 10 <= 4 and not 12 <= r.guests % 100 <= 14 else 'osób')})"
    if a.cwton:
        name += f", nr CWTON {a.cwton}"
    items = [{"name": name, "quantity": 1, "unit": unit, "unit_price": total - fee, "vat_rate": a.vat_rate or "8"}]
    if fee:
        items.append({"name": "Sprzątanie końcowe", "quantity": 1, "unit": unit, "unit_price": fee,
                      "vat_rate": a.vat_rate or "8"})
    return items


def invoice_data(r: Reservation, kind: str = "vat", amount: Decimal | None = None) -> dict:
    """Dane do services.create_invoice_draft. kind "proforma" = prosba o zaliczke na kwote `amount`."""
    a = r.apartment
    if kind == "proforma":
        items = [{"name": f"Zaliczka za pobyt – {a.name}, {r.date_from:%d.%m}–{r.date_to:%d.%m.%Y}", "quantity": 1,
                  "unit": "usł.", "unit_price": amount, "vat_rate": a.vat_rate or "8"}]
    else:
        items = invoice_items(r)
    return dict(company=r.company_id, kind=kind, prices_gross=True, payment_method="transfer",
                sale_date=r.date_to.isoformat() if kind == "vat" else None, buyer={"contractor_id": r.contractor_id},
                items=items, due_days=0 if kind == "vat" else 3,
                internal_notes=f"Rezerwacja {a.name} {r.date_from:%d.%m.%Y}–{r.date_to:%d.%m.%Y}")


# ---------------------------------------------------------------- sprzatanie

def sync_cleaning(db: Session, r: Reservation) -> CleaningTask | None:
    """Jedno sprzatanie na rezerwacje, w dniu wyjazdu, u domyslnej osoby apartamentu. Odwolana rezerwacja:
    sprzatanie, ktorego nikt nie zaczal, znika; zaczete zostaje (ktos tam byl)."""
    t = db.scalar(select(CleaningTask).where(CleaningTask.reservation_id == r.id)) if r.id else None
    if r.status not in ACTIVE:
        if t is not None and t.status == "todo":
            db.delete(t)
            return None
        return t
    if t is None:
        t = CleaningTask(company_id=r.company_id, apartment_id=r.apartment_id, reservation_id=r.id, day=r.date_to,
                         assignee_user_id=r.apartment.cleaner_user_id if r.apartment else None, status="todo",
                         checked_json="[]", problem="", note="")
        db.add(t)
        return t
    if t.status == "todo":  # zmiana dat albo apartamentu przed sprzataniem
        if t.apartment_id != r.apartment_id:
            t.assignee_user_id = r.apartment.cleaner_user_id if r.apartment else t.assignee_user_id
        t.apartment_id, t.day = r.apartment_id, r.date_to
    return t


def next_arrival(db: Session, apartment_id: int, day: dt.date) -> Reservation | None:
    """Najblizszy przyjazd do apartamentu od dnia `day` (wlacznie)."""
    return db.scalar(select(Reservation).where(Reservation.apartment_id == apartment_id,
                                               Reservation.status.in_(("tentative", "confirmed")),
                                               Reservation.date_from >= day)
                     .order_by(Reservation.date_from, Reservation.id).limit(1))


def deadline(db: Session, t: CleaningTask) -> dict:
    """Do kiedy apartament ma byc gotowy: przyjazd nastepnego goscia. urgent = przyjazd dzis/jutro, alarm =
    przyjazd dzis, a sprzatanie nie jest gotowe."""
    nxt = next_arrival(db, t.apartment_id, t.day)
    if nxt is None:
        return {"label": "brak kolejnej rezerwacji", "urgent": False, "alarm": False, "arrival": None}
    when = nxt.date_from
    t0 = today()
    hour = t.apartment.checkin_time or "15:00"
    if when == t0:
        label = f"gość dziś o {hour}"
    elif when == t0 + dt.timedelta(days=1):
        label = f"gość jutro o {hour}"
    else:
        label = f"gość {when:%d.%m} o {hour}"
    return {"label": label, "urgent": when <= t0 + dt.timedelta(days=1), "alarm": when <= t0 and not t.is_ready,
            "arrival": nxt}


def tasks_for(db: Session, company_id: int, start: dt.date, end: dt.date, assignee: int | None = None) -> list[CleaningTask]:
    q = select(CleaningTask).where(CleaningTask.company_id == company_id, CleaningTask.day >= start,
                                   CleaningTask.day <= end)
    if assignee is not None:
        q = q.where(CleaningTask.assignee_user_id == assignee)
    return list(db.scalars(q.order_by(CleaningTask.day, CleaningTask.id)))


def overdue_for(db: Session, company_id: int, before: dt.date, assignee: int | None = None) -> list[CleaningTask]:
    q = select(CleaningTask).where(CleaningTask.company_id == company_id, CleaningTask.day < before,
                                   CleaningTask.status.in_(("todo", "in_progress")))
    if assignee is not None:
        q = q.where(CleaningTask.assignee_user_id == assignee)
    return list(db.scalars(q.order_by(CleaningTask.day, CleaningTask.id)))


def board(db: Session, company_id: int, day: dt.date | None = None) -> list[dict]:
    """Tablica stanu: kazdy aktywny apartament z dzisiejszym/zaleglym sprzataniem, kolorem i terminem."""
    day = day or today()
    apts = apartments(db, company_id)
    pending = overdue_for(db, company_id, day) + tasks_for(db, company_id, day, day)
    by_apt: dict[int, list[CleaningTask]] = {}
    for t in pending:
        by_apt.setdefault(t.apartment_id, []).append(t)
    out = []
    for a in apts:
        ts = by_apt.get(a.id, [])
        open_ = [t for t in ts if not t.is_ready]
        t = open_[0] if open_ else (ts[-1] if ts else None)
        dl = deadline(db, t) if t is not None else None
        if t is None:
            state, label = "free", "bez sprzątania dziś"
        elif dl and dl["alarm"]:
            state, label = "alarm", "nieposprzątany, " + dl["label"]
        elif t.status == "in_progress":
            state, label = "work", "w trakcie"
        elif t.is_ready:
            state, label = "ready", t.status_label
        else:
            state, label = "todo", "do sprzątania"
        out.append({"a": a, "t": t, "state": state, "label": label, "deadline": dl})
    order = {"alarm": 0, "todo": 1, "work": 2, "ready": 3, "free": 4}
    out.sort(key=lambda x: (order[x["state"]], x["a"].position, x["a"].name))
    return out


def checked(t: CleaningTask) -> list[str]:
    try:
        v = json.loads(t.checked_json or "[]")
    except ValueError:
        return []
    return [str(x) for x in v] if isinstance(v, list) else []


def set_status(t: CleaningTask, status: str, who: str) -> None:
    if status not in CLEANING_STATUSES:
        raise ApartmentError("Nieznany stan sprzątania.")
    t.status = status
    if status == "in_progress" and t.started_at is None:
        t.started_at = now()
    if status == "done":
        t.done_at, t.done_by = now(), who[:100]
    if status == "checked":
        t.checked_by = who[:100]
        if t.done_at is None:
            t.done_at, t.done_by = now(), who[:100]
    if status == "todo":
        t.started_at = t.done_at = None
        t.done_by = t.checked_by = ""


def month_summary(db: Session, company_id: int, year: int, month: int) -> dict:
    """Zestawienie miesiaca: ile sprzatan zrobila kazda osoba (gotowe albo sprawdzone), z lista apartamentow."""
    start = dt.date(year, month, 1)
    end = dt.date(year + (month == 12), month % 12 + 1, 1)
    rows = list(db.scalars(select(CleaningTask).where(
        CleaningTask.company_id == company_id, CleaningTask.day >= start, CleaningTask.day < end)
        .order_by(CleaningTask.day, CleaningTask.id)))
    people: dict = {}
    for t in rows:
        key = t.assignee_user_id or 0
        p = people.setdefault(key, {"user": t.assignee, "done": 0, "open": 0, "tasks": []})
        if t.is_ready:
            p["done"] += 1
        else:
            p["open"] += 1
        p["tasks"].append(t)
    ordered = sorted(people.values(), key=lambda p: (p["user"] is None, (p["user"].name or p["user"].login)
                                                     if p["user"] else ""))
    return {"start": start, "people": ordered, "total": sum(p["done"] for p in ordered),
            "label": f"{MONTHS[month - 1]} {year}", "prev": (start - dt.timedelta(days=1)).replace(day=1), "next": end}
