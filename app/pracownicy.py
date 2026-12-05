"""Modul "Pracownicy" (etap 1, wlasciciel 2026-12-04 18:43): kartoteka, urlopy i nieobecnosci, ewidencja czasu pracy.

Zasady wlasciciela:
- pracownik ma wlasny panel (/moj, rola "pracownik"): zaznacza czas pracy, sklada wnioski;
- pracownik NIE zmienia niczego po zapisaniu; poprawia tylko szef, a kazda poprawka zostaje w historii
  (kto, kiedy, dlaczego, co bylo, co jest). Pracownik moze poprosic o poprawke;
- Sygnavo liczy dni robocze, swieta (app/swieta.py) i rodzaje nieobecnosci (np. krwiodawstwo);
- cena 9 zl netto miesiecznie za kazdego pracownika w kartotece (EMPLOYEE_PRICE), konto "Pracownik" nie placi
  ceny planu.

Logika jest tu, strony w app/pracownicy_web.py. Oddzielenie firm: kazda tabela ma company_id (app/tenancy.py),
a funkcje dodatkowo filtruja po firmie.
"""
from __future__ import annotations

import datetime as dt
import json
import math
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from . import clock, swieta
from .models import (Absence, AbsenceChange, AppSetting, Company, Employee, LeaveYear, TimeCorrection, TimeEntry,
                     TimeEntryChange, User, WorkMonth)

FEATURE = "pracownicy"
EMPLOYEE_PRICE = Decimal("9")  # zl netto miesiecznie za pracownika w kartotece (decyzja 4.12.2026)

# Systemy czasu pracy (Kodeks pracy). "Nienormowany czas pracy" nie jest pojeciem z KP; zwykle chodzi o zadaniowy.
WORK_SYSTEMS = {
    "podstawowy": ("Podstawowy (art. 129 KP)", "8 h dziennie i przeciętnie 40 h tygodniowo; każda godzina ponad normę dnia to nadgodzina."),
    "rownowazny": ("Równoważny (art. 135 KP)", "Do 12 h dziennie w jedne dni, krócej w inne; rozliczenie w miesiącu: "
                   "nadgodziny dopiero ponad wymiar miesiąca (i ponad 12 h w dniu)."),
    "ruchomy": ("Ruchomy rozkład (art. 140¹ KP)", "Różne godziny rozpoczęcia pracy; godziny i nadgodziny liczone jak "
                "w podstawowym."),
    "zadaniowy": ("Zadaniowy (art. 140 KP)", "Czas pracy mierzony zadaniami, bez ewidencji godzin (art. 149 § 2 KP)."),
}
EQUIV_MAX_DAY = 720  # art. 135 par. 1 KP: w systemie rownowaznym do 12 h na dobe

CONTRACT_KINDS = {"praca": "Umowa o pracę", "zlecenie": "Umowa zlecenie", "b2b": "Współpraca B2B", "inne": "Inna"}


@dataclass(frozen=True)
class Kind:
    label: str
    short: str
    color: str
    employee: bool = True  # pracownik moze zlozyc taki wniosek
    limit: int = 0  # dni w roku kalendarzowym (0 = bez limitu w programie)
    hours: bool = False  # mozna wpisac czesc dnia w godzinach
    hint: str = ""
    must_grant: str = ""  # pracodawca nie moze odmowic: podstawa prawna (szef ma "Przyjmij" zamiast "Odrzuc")


# Krwiodawstwo: art. 9 ust. 1 pkt 1 ustawy o publicznej sluzbie krwi (Dz.U. 2024 poz. 281): dzien oddania krwi
# i dzien nastepny, na stale od 20.04.2023. Dawniej bylo tu ustawienie "1 albo 2 dni" (wlasciciel 5.12: zawsze 2).
KREW_PODSTAWA = "art. 9 ust. 1 ustawy o publicznej służbie krwi"

KINDS: dict[str, Kind] = {
    "wypoczynkowy": Kind("Urlop wypoczynkowy", "U", "#2563eb", hint="Z puli urlopu na ten rok."),
    "na_zadanie": Kind("Urlop na żądanie", "UŻ", "#0891b2", limit=4,
                       hint="Do 4 dni w roku, z puli urlopu wypoczynkowego. Zgłoś najpóźniej w dniu urlopu."),
    "okolicznosciowy": Kind("Urlop okolicznościowy", "UO", "#7c3aed", must_grant="§ 15 rozporządzenia o zwolnieniach od pracy",
                            hint="2 dni: ślub, narodziny dziecka, pogrzeb bliskiej osoby; 1 dzień: ślub dziecka, "
                                 "pogrzeb rodzeństwa, dziadków, teściów. Napisz w komentarzu, z jakiej okazji."),
    "opieka_dziecko": Kind("Opieka nad dzieckiem do 14 lat", "OD", "#db2777", limit=2, hours=True,
                           must_grant="art. 188 KP",
                           hint="2 dni albo 16 godzin w roku."),
    "sila_wyzsza": Kind("Siła wyższa (pilna sprawa rodzinna)", "SW", "#ea580c", limit=2, hours=True,
                        must_grant="art. 148¹ KP",
                        hint="2 dni albo 16 godzin w roku, połowa wynagrodzenia."),
    "opiekunczy": Kind("Urlop opiekuńczy", "UOP", "#9333ea", limit=5, hint="Do 5 dni w roku, bezpłatny.",
                       must_grant="art. 173¹ KP"),
    "bezplatny": Kind("Urlop bezpłatny", "UB", "#64748b"),
    "odbior_nadgodzin": Kind("Odbiór nadgodzin", "ON", "#0d9488", hours=True),
    "za_swieto": Kind("Dzień wolny za święto w sobotę", "WS", "#16a34a"),
    "krwiodawstwo": Kind("Krwiodawstwo", "K", "#dc2626", must_grant=KREW_PODSTAWA,
                         hint="2 dni płatnego wolnego: dzień oddania krwi i następny dzień (art. 9 ustawy o publicznej "
                              "służbie krwi). Szef nie może odmówić. Dołącz zdjęcie zaświadczenia z centrum "
                              "krwiodawstwa (można też później, w Moim panelu)."),
    "l4": Kind("Zwolnienie lekarskie (L4)", "L4", "#b45309", must_grant="zwolnienie lekarskie usprawiedliwia nieobecność",
               hint="Wpisz tylko daty. Nie podawaj choroby; możesz dołączyć zdjęcie zwolnienia."),
    "badania": Kind("Badania lekarskie", "BL", "#0284c7", hours=True),
    "szkolenie": Kind("Szkolenie", "SZ", "#4f46e5", hours=True),
    "inna": Kind("Inna usprawiedliwiona nieobecność", "NU", "#475569", hours=True),
    "nieusprawiedliwiona": Kind("Nieobecność nieusprawiedliwiona", "NN", "#111827", employee=False),
}
# Dokumenty pracownika (wlasciciel 5.12.2026: "CV, zaswiadczenie lekarskie, BHP z datami waznosci"). Grupy wedlug
# czesci akt osobowych z rozporzadzenia w sprawie dokumentacji pracowniczej (Dz.U. 2024 poz. 535, par. 3) oraz
# osobna grupa uprawnien. expires=True: dokument ma date waznosci (pilnujemy terminu).
@dataclass(frozen=True)
class DocKind:
    label: str
    group: str
    expires: bool = False
    hint: str = ""


DOC_GROUPS = {
    "A": "A: przed zatrudnieniem",
    "B": "B: przebieg zatrudnienia",
    "U": "Uprawnienia i kwalifikacje",
    "C": "C: koniec zatrudnienia",
    "I": "Inne",
}
DOC_KINDS: dict[str, DocKind] = {
    "cv": DocKind("CV", "A"),
    "kwestionariusz": DocKind("Kwestionariusz osobowy (kandydat)", "A"),
    "swiadectwo_pracy_poprz": DocKind("Świadectwo pracy z poprzedniej pracy", "A"),
    "dyplom": DocKind("Dyplom, świadectwo szkolne, certyfikat", "A"),
    "badania_wstepne": DocKind("Badania lekarskie wstępne (orzeczenie)", "A", True,
                               "Data ważności: termin następnego badania z orzeczenia lekarza medycyny pracy."),
    "umowa": DocKind("Umowa o pracę", "B"),
    "aneks": DocKind("Aneks do umowy", "B"),
    "informacja_warunki": DocKind("Informacja o warunkach zatrudnienia", "B"),
    "zakres_obowiazkow": DocKind("Zakres obowiązków", "B"),
    "badania_okresowe": DocKind("Badania lekarskie okresowe (orzeczenie)", "B", True,
                                "Data ważności: termin następnego badania z orzeczenia."),
    "badania_kontrolne": DocKind("Badania lekarskie kontrolne (po L4 ponad 30 dni)", "B", True),
    "bhp_wstepne": DocKind("Szkolenie BHP wstępne (instruktaż ogólny i stanowiskowy)", "B", True,
                           "Data ważności: termin pierwszego szkolenia okresowego (do 12 miesięcy, kierownicy do 6)."),
    "bhp_okresowe": DocKind("Szkolenie BHP okresowe", "B", True,
                            "Stanowiska robotnicze co najmniej co 3 lata (szczególnie niebezpieczne co rok), "
                            "kierownicy i inżynieryjno-techniczni co 5 lat, administracyjno-biurowi co 6 lat."),
    "ryzyko_zawodowe": DocKind("Zapoznanie z ryzykiem zawodowym", "B"),
    "regulamin": DocKind("Zapoznanie z regulaminem pracy i przepisami BHP", "B"),
    "pit2": DocKind("PIT-2 i oświadczenia podatkowe", "B"),
    "rodzicielskie": DocKind("Oświadczenie o uprawnieniach rodzicielskich (art. 188 KP)", "B"),
    "rodo": DocKind("Zgoda RODO, zgoda na wizerunek", "B"),
    "odziez": DocKind("Karta przydziału odzieży i środków ochrony", "B", True),
    "sanepid": DocKind("Orzeczenie do celów sanitarno-epidemiologicznych", "U", True),
    "prawo_jazdy": DocKind("Prawo jazdy", "U", True),
    "kierowca_kwalifikacja": DocKind("Świadectwo kwalifikacji zawodowej kierowcy, badania kierowcy", "U", True),
    "sep": DocKind("Uprawnienia SEP (elektryczne, gazowe)", "U", True),
    "udt": DocKind("Uprawnienia UDT (wózki, podesty, dźwigi)", "U", True),
    "uprawnienia_inne": DocKind("Inne uprawnienia, certyfikat", "U", True),
    "swiadectwo_pracy": DocKind("Świadectwo pracy (wydane)", "C"),
    "wypowiedzenie": DocKind("Wypowiedzenie, rozwiązanie umowy", "C"),
    "inny": DocKind("Inny dokument", "I", True),
}
SOON_DAYS = 30  # ile dni przed koncem waznosci ostrzegamy


def doc_state(d, today: dt.date) -> str:
    """'' (bez daty), 'ok', 'soon' (do SOON_DAYS dni), 'over' (po terminie)."""
    if d.valid_until is None:
        return ""
    if d.valid_until < today:
        return "over"
    return "soon" if (d.valid_until - today).days <= SOON_DAYS else "ok"


def documents(db: Session, company_id: int, employee_id: int) -> list:
    from .models import EmployeeDocument
    return list(db.scalars(select(EmployeeDocument).where(EmployeeDocument.company_id == company_id,
                                                          EmployeeDocument.employee_id == employee_id)
                           .order_by(EmployeeDocument.kind, EmployeeDocument.valid_until.desc(),
                                     EmployeeDocument.id.desc())))


def current_terms(docs: list, today: dt.date) -> list[dict]:
    """Najnowszy dokument z data waznosci dla kazdego rodzaju (starsze zastapione nowszym). Do Mojego panelu,
    listy pracownikow i Startu."""
    best: dict[str, object] = {}
    for d in docs:
        if d.valid_until is None:
            continue
        key = d.kind if d.kind != "inny" else f"inny:{d.title.strip().lower()}"
        if key not in best or d.valid_until > best[key].valid_until:
            best[key] = d
    out = [{"doc": d, "label": (d.title if d.kind == "inny" and d.title else DOC_KINDS.get(d.kind, DOC_KINDS["inny"]).label),
            "state": doc_state(d, today)} for d in best.values()]
    return sorted(out, key=lambda x: x["doc"].valid_until)


def expiring(db: Session, company_id: int, today: dt.date) -> list[dict]:
    """Terminy po czasie albo konczace sie w SOON_DAYS dni, dla aktywnych pracownikow firmy."""
    from .models import EmployeeDocument
    rows = list(db.scalars(select(EmployeeDocument).join(Employee, Employee.id == EmployeeDocument.employee_id)
                           .where(EmployeeDocument.company_id == company_id, Employee.active.is_(True),
                                  EmployeeDocument.valid_until.is_not(None))))
    by_emp: dict[int, list] = {}
    for d in rows:
        by_emp.setdefault(d.employee_id, []).append(d)
    out = []
    for docs in by_emp.values():
        out += [t for t in current_terms(docs, today) if t["state"] in ("soon", "over")]
    return sorted(out, key=lambda x: x["doc"].valid_until)


# Nieobecnosci, do ktorych dolacza sie dokument (pracownik moze go dodac tez pozniej w Moim panelu).
PROOF_KINDS = ("krwiodawstwo", "l4", "okolicznosciowy", "opieka_dziecko", "badania", "szkolenie", "inna")
LEAVE_KINDS = ("wypoczynkowy", "na_zadanie")  # z puli urlopu wypoczynkowego

STATUSES = {"pending": "Czeka na decyzję", "approved": "Zaakceptowany", "rejected": "Odrzucony",
            "cancelled": "Anulowany"}
ACTIVE_STATUSES = ("pending", "approved")

DEFAULT_SETTINGS = {"krew_dni": 2, "noc_od": 22}
MAX_FILE = 10 * 1024 * 1024


class EmployeeError(ValueError):
    """Blad do pokazania uzytkownikowi (zle dane, limit, zamkniety miesiac)."""


# ------------------------------------------------------------------ ustawienia firmy

def _settings_key(company_id: int) -> str:
    return f"pracownicy:{company_id}"


def settings(db: Session, company_id: int) -> dict:
    row = db.get(AppSetting, _settings_key(company_id))
    out = dict(DEFAULT_SETTINGS)
    if row is not None and row.value:
        try:
            data = json.loads(row.value)
            out["krew_dni"] = 2  # zawsze 2 dni (ustawa); dawne "1" z zapisanych ustawien nie dziala
            out["noc_od"] = 21 if int(data.get("noc_od", 22)) == 21 else 22
        except (ValueError, TypeError):
            pass
    return out


def save_settings(db: Session, company_id: int, krew_dni: int, noc_od: int) -> dict:
    data = {"krew_dni": 2, "noc_od": 21 if noc_od == 21 else 22}
    row = db.get(AppSetting, _settings_key(company_id))
    if row is None:
        row = AppSetting(key=_settings_key(company_id), value="")
        db.add(row)
    row.value = json.dumps(data)
    return data


# ------------------------------------------------------------------ kartoteka

def employees(db: Session, company_id: int, active: bool | None = True, q: str = "") -> list[Employee]:
    from . import search

    cond = [Employee.company_id == company_id]
    if active is not None:
        cond.append(Employee.active.is_(active))
    if q.strip():
        cond.append(search.match(q, Employee.first_name, Employee.last_name, Employee.position, Employee.email,
                                 Employee.phone))
    return list(db.scalars(select(Employee).where(*cond).order_by(Employee.last_name, Employee.first_name,
                                                                   Employee.id)))


def get_employee(db: Session, company_id: int, eid) -> Employee | None:
    try:
        eid = int(eid)
    except (TypeError, ValueError):
        return None
    e = db.get(Employee, eid)
    return e if e is not None and e.company_id == company_id else None


def for_user(db: Session, user_id: int | None) -> Employee | None:
    """Karta pracownika polaczona z kontem (panel "Moj panel"). Tylko aktywna."""
    if not user_id:
        return None
    return db.scalar(select(Employee).where(Employee.user_id == user_id, Employee.active.is_(True))
                     .order_by(Employee.id).limit(1))


def org_employee_count(db: Session, org_id: int) -> int:
    """Pracownicy w kartotekach wszystkich firm organizacji (do ceny 9 zl za pracownika)."""
    from . import tenancy

    with tenancy.scope(None):
        return db.scalar(select(func.count(Employee.id)).join(Company, Company.id == Employee.company_id)
                         .where(Company.organisation_id == org_id, Employee.active.is_(True))) or 0


def _date(v) -> dt.date | None:
    v = (v or "").strip() if isinstance(v, str) else v
    if not v:
        return None
    if isinstance(v, dt.date):
        return v
    for fmt in ("%Y-%m-%d", "%d.%m.%Y", "%d,%m,%Y", "%d-%m-%Y", "%d/%m/%Y"):
        try:
            return dt.datetime.strptime(v, fmt).date()
        except ValueError:
            continue
    raise EmployeeError(f"Niepoprawna data: {v}. Wpisz np. 1.12.2026.")


def _time(v: str, what: str) -> dt.time:
    v = (v or "").strip().replace(".", ":").replace(",", ":")
    if v.isdigit() and len(v) <= 2:
        v += ":00"
    try:
        h, m = v.split(":")
        return dt.time(int(h), int(m))
    except (ValueError, TypeError):
        raise EmployeeError(f"{what}: wpisz godzinę, np. 8:00.")


def apply_form(e: Employee, form) -> None:
    """Dane z formularza karty pracownika (szef)."""
    g = lambda k: (form.get(k) or "").strip()  # noqa: E731
    e.first_name, e.last_name = g("first_name")[:100], g("last_name")[:100]
    if not e.first_name or not e.last_name:
        raise EmployeeError("Wpisz imię i nazwisko pracownika.")
    e.email = g("email").lower()[:200]
    e.phone, e.position = g("phone")[:40], g("position")[:120]
    e.address = g("address")[:1000]
    kind = g("contract_kind") or "praca"
    e.contract_kind = kind if kind in CONTRACT_KINDS else "praca"
    e.contract_from, e.contract_to = _date(g("contract_from")), _date(g("contract_to"))
    if e.contract_from and e.contract_to and e.contract_to < e.contract_from:
        raise EmployeeError("Data końca umowy jest wcześniejsza niż początek.")
    try:
        fte = Decimal(g("fte").replace(",", ".") or "1")
    except ArithmeticError:
        raise EmployeeError("Wymiar etatu wpisz jako liczbę, np. 1 albo 0,5.")
    if not Decimal("0.05") <= fte <= Decimal("1"):
        raise EmployeeError("Wymiar etatu: od 0,05 do 1.")
    e.fte = fte.quantize(Decimal("0.01"))
    norm = g("daily_hours").replace(",", ".")
    try:
        minutes = round(float(norm) * 60) if norm else round(480 * float(e.fte))
    except ValueError:
        raise EmployeeError("Norma dobowa: wpisz liczbę godzin, np. 8.")
    if not 30 <= minutes <= 720:
        raise EmployeeError("Norma dobowa: od 0,5 do 12 godzin.")
    e.daily_minutes = minutes
    try:
        years, months = int(g("prior_years") or 0), int(g("prior_rest") or 0)
    except ValueError:
        raise EmployeeError("Wcześniejszy staż: wpisz pełne lata i miesiące.")
    if years < 0 or months < 0 or years > 60 or months > 11:
        raise EmployeeError("Wcześniejszy staż: lata 0–60, miesiące 0–11.")
    e.prior_months = years * 12 + months
    ws = g("work_system") or "podstawowy"
    e.work_system = ws if ws in WORK_SYSTEMS else "podstawowy"
    e.no_hours = bool(form.get("no_hours")) or e.work_system == "zadaniowy"
    e.notes = g("notes")[:5000]


def months_between(a: dt.date, b: dt.date) -> int:
    """Pelne miesiace od a do b."""
    if b < a:
        return 0
    m = (b.year - a.year) * 12 + b.month - a.month
    if b.day < a.day:
        m -= 1
    return max(0, m)


def staz_months(e: Employee, at: dt.date) -> int:
    here = months_between(e.contract_from, at) if e.contract_from and e.contract_kind == "praca" else 0
    return (e.prior_months or 0) + here


def auto_leave_days(e: Employee, year: int) -> int:
    """Wymiar urlopu wypoczynkowego w roku (moje wyliczenie, szef moze poprawic):
    20 dni przy stazu < 10 lat, 26 przy >= 10 lat do konca roku (art. 154 par. 1 KP); niepelny etat
    proporcjonalnie, niepelny dzien w gore (art. 154 par. 2); rok przyjecia i odejscia proporcjonalnie
    do miesiecy pracy w tym roku (art. 155^1), w gore do pelnego dnia."""
    if e.contract_kind != "praca":
        return 0
    base = 26 if staz_months(e, dt.date(year, 12, 31)) >= 120 else 20
    first_m, last_m = 1, 12
    if e.contract_from and e.contract_from.year == year:
        first_m = e.contract_from.month
    if e.contract_from and e.contract_from.year > year:
        return 0
    end = e.ended_on or e.contract_to
    if end and end.year == year:
        last_m = end.month
    if end and end.year < year:
        return 0
    months = max(0, last_m - first_m + 1)
    return math.ceil(Decimal(base) * Decimal(e.fte or 1) * months / 12)


def _used_in_year(db: Session, e: Employee, year: int, kinds, statuses=("approved",), skip_id=None) -> Decimal:
    """Dni (godziny przeliczone na dni normy dobowej) nieobecnosci danego rodzaju w roku."""
    first, last = dt.date(year, 1, 1), dt.date(year, 12, 31)
    cond = [Absence.employee_id == e.id, Absence.kind.in_(kinds), Absence.status.in_(statuses),
            Absence.date_from <= last, Absence.date_to >= first]
    if skip_id:
        cond.append(Absence.id != skip_id)
    total = Decimal("0")
    for a in db.scalars(select(Absence).where(*cond)):
        if a.hours:
            total += Decimal(a.hours * 60) / Decimal(e.daily_minutes or 480)
        else:
            total += swieta.workdays_between(max(a.date_from, first), min(a.date_to, last))
    return total.quantize(Decimal("0.01"), ROUND_HALF_UP)


def leave_year(db: Session, e: Employee, year: int) -> LeaveYear:
    """Wymiar urlopu na rok; brak wiersza = tworzymy z wyliczenia (zalegly = to, co zostalo z poprzedniego roku)."""
    row = db.scalar(select(LeaveYear).where(LeaveYear.employee_id == e.id, LeaveYear.year == year))
    if row is not None:
        return row
    prev = db.scalar(select(LeaveYear).where(LeaveYear.employee_id == e.id, LeaveYear.year == year - 1))
    carry = 0
    if prev is not None:
        carry = max(0, int(prev.days + prev.carryover - _used_in_year(db, e, year - 1, LEAVE_KINDS)))
    row = LeaveYear(company_id=e.company_id, employee_id=e.id, year=year, days=auto_leave_days(e, year),
                    carryover=carry, auto=True)
    db.add(row)
    db.flush()
    return row


def _num(d: Decimal) -> Decimal | int:
    return int(d) if d == d.to_integral_value() else d.normalize()


def balance(db: Session, e: Employee, year: int) -> dict:
    """Saldo urlopu wypoczynkowego: nalezne + zalegle - wykorzystane - czekajace."""
    ly = leave_year(db, e, year)
    used = _used_in_year(db, e, year, LEAVE_KINDS)
    pending = _used_in_year(db, e, year, LEAVE_KINDS, statuses=("pending",))
    total = ly.days + ly.carryover
    return {"year": year, "days": ly.days, "carryover": ly.carryover, "total": total, "used": _num(used),
            "pending": _num(pending), "left": _num(Decimal(total) - used - pending), "auto": ly.auto,
            "na_zadanie": _num(_used_in_year(db, e, year, ("na_zadanie",), statuses=ACTIVE_STATUSES))}


def limits(db: Session, e: Employee, year: int) -> list[dict]:
    """Wykorzystanie rodzajow z rocznym limitem (na zadanie, opieka nad dzieckiem, sila wyzsza, opiekunczy)."""
    out = []
    for key, k in KINDS.items():
        if k.limit:
            used = _used_in_year(db, e, year, (key,), statuses=ACTIVE_STATUSES)
            out.append({"key": key, "label": k.label, "limit": k.limit, "used": _num(used),
                        "left": _num(max(Decimal("0"), Decimal(k.limit) - used))})
    return out


# ------------------------------------------------------------------ zamkniete miesiace

def is_closed(db: Session, company_id: int, year: int, month: int) -> bool:
    return db.scalar(select(WorkMonth.id).where(WorkMonth.company_id == company_id, WorkMonth.year == year,
                                                WorkMonth.month == month, WorkMonth.closed_at.is_not(None))) is not None


def closed_month_in(db: Session, company_id: int, start: dt.date, end: dt.date) -> str:
    """Pierwszy zamkniety miesiac w okresie jako "12.2026" albo ""."""
    y, m = start.year, start.month
    while (y, m) <= (end.year, end.month):
        if is_closed(db, company_id, y, m):
            return f"{m:02d}.{y}"
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return ""


def _check_open(db: Session, company_id: int, start: dt.date, end: dt.date) -> None:
    closed = closed_month_in(db, company_id, start, end)
    if closed:
        raise EmployeeError(f"Miesiąc {closed} jest zamknięty. Zmiany w nim może zrobić szef po ponownym otwarciu "
                            "miesiąca w Czasie pracy.")


def set_closed(db: Session, company_id: int, year: int, month: int, closed: bool, actor: str) -> None:
    row = db.scalar(select(WorkMonth).where(WorkMonth.company_id == company_id, WorkMonth.year == year,
                                            WorkMonth.month == month))
    if row is None:
        row = WorkMonth(company_id=company_id, year=year, month=month)
        db.add(row)
    row.closed_at = clock.now_utc() if closed else None
    row.closed_by = actor[:100] if closed else ""


# ------------------------------------------------------------------ nieobecnosci

def count_days(kind: str, start: dt.date, end: dt.date, hours: int) -> int:
    if hours:
        return 0
    return swieta.workdays_between(start, end)


def absences(db: Session, company_id: int, status: str | None = None, employee_id: int | None = None,
             start: dt.date | None = None, end: dt.date | None = None) -> list[Absence]:
    cond = [Absence.company_id == company_id]
    if status:
        cond.append(Absence.status == status)
    if employee_id:
        cond.append(Absence.employee_id == employee_id)
    if start:
        cond.append(Absence.date_to >= start)
    if end:
        cond.append(Absence.date_from <= end)
    return list(db.scalars(select(Absence).where(*cond).order_by(Absence.date_from.desc(), Absence.id.desc())))


def validate(db: Session, e: Employee, kind: str, start: dt.date, end: dt.date, hours: int, by_employee: bool,
             skip_id: int | None = None) -> int:
    """Sprawdza wniosek; zwraca liczbe dni roboczych. Rzuca EmployeeError z czytelnym powodem."""
    k = KINDS.get(kind)
    if k is None or (by_employee and not k.employee):
        raise EmployeeError("Wybierz rodzaj nieobecności.")
    if end < start:
        raise EmployeeError("Data „do” jest wcześniejsza niż „od”.")
    if (end - start).days > 366:
        raise EmployeeError("Jeden wniosek może obejmować najwyżej rok.")
    if hours:
        if not k.hours:
            raise EmployeeError(f"{k.label}: wpisuje się całe dni, bez godzin.")
        if start != end:
            raise EmployeeError("Nieobecność w godzinach wpisz dla jednego dnia.")
        if not 1 <= hours <= max(1, (e.daily_minutes or 480) // 60):
            raise EmployeeError(f"Liczba godzin: od 1 do {max(1, (e.daily_minutes or 480) // 60)}.")
        if not swieta.is_workday(start):
            raise EmployeeError("Ten dzień nie jest dniem roboczym.")
    days = count_days(kind, start, end, hours)
    if not hours and days == 0 and kind not in ("l4", "bezplatny"):
        raise EmployeeError("W wybranym okresie nie ma dni roboczych (weekend albo święto).")
    if by_employee and kind == "na_zadanie" and start < clock.today_local():
        raise EmployeeError("Urlop na żądanie zgłasza się najpóźniej w dniu urlopu, nie wstecz.")
    _check_open(db, e.company_id, start, end)
    clash = db.scalar(select(Absence).where(
        Absence.employee_id == e.id, Absence.status.in_(ACTIVE_STATUSES), Absence.date_from <= end,
        Absence.date_to >= start, *( [Absence.id != skip_id] if skip_id else [])).limit(1))
    if clash is not None and not (hours and clash.hours):
        raise EmployeeError(f"W tym czasie jest już wpis: {KINDS[clash.kind].label if clash.kind in KINDS else clash.kind}"
                            f" {clash.date_from:%d.%m}–{clash.date_to:%d.%m} ({STATUSES.get(clash.status, '')}).")
    per_year: dict[int, Decimal] = {}
    for y in range(start.year, end.year + 1):
        a, b = max(start, dt.date(y, 1, 1)), min(end, dt.date(y, 12, 31))
        per_year[y] = (Decimal(hours * 60) / Decimal(e.daily_minutes or 480) if hours
                       else Decimal(swieta.workdays_between(a, b)))
    for y, need in per_year.items():
        if k.limit:
            used = _used_in_year(db, e, y, (kind,), statuses=ACTIVE_STATUSES, skip_id=skip_id)
            if used + need > k.limit:
                left = max(Decimal("0"), Decimal(k.limit) - used)
                raise EmployeeError(f"{k.label}: limit {k.limit} dni w roku {y}, zostało {_num(left)}.")
        if kind in LEAVE_KINDS:
            ly = leave_year(db, e, y)
            taken = _used_in_year(db, e, y, LEAVE_KINDS, statuses=ACTIVE_STATUSES, skip_id=skip_id)
            left = Decimal(ly.days + ly.carryover) - taken
            if need > left:
                raise EmployeeError(f"Za mało urlopu w {y}: zostało {_num(max(Decimal('0'), left))} dni, "
                                    f"wniosek to {_num(need)} dni.")
    return days


def create(db: Session, e: Employee, kind: str, start: dt.date, end: dt.date, hours: int, comment: str,
           actor: str, by_employee: bool) -> Absence:
    """Nowy wniosek (pracownik: czeka na decyzje) albo wpis szefa (od razu zaakceptowany)."""
    if kind == "krwiodawstwo" and start == end and not hours and settings(db, e.company_id)["krew_dni"] == 2:
        end = start + dt.timedelta(days=1)
    days = validate(db, e, kind, start, end, hours, by_employee)
    a = Absence(company_id=e.company_id, employee_id=e.id, kind=kind, date_from=start, date_to=end, hours=hours,
                days=days, status="pending" if by_employee else "approved", comment=(comment or "").strip()[:2000],
                created_by=actor[:100])
    if not by_employee:
        a.decided_by, a.decided_at = actor[:100], clock.now_utc()
    db.add(a)
    db.flush()
    return a


def decide(db: Session, a: Absence, approve: bool, answer: str, actor: str) -> None:
    if a.status != "pending":
        raise EmployeeError("Ten wniosek ma już decyzję.")
    k = KINDS.get(a.kind)
    if not approve and k is not None and k.must_grant:
        raise EmployeeError(f"{k.label}: pracodawca nie może odmówić ({k.must_grant}). Możesz poprosić o zaświadczenie.")
    if approve:
        validate(db, a.employee, a.kind, a.date_from, a.date_to, a.hours, False, skip_id=a.id)
    else:
        _check_open(db, a.company_id, a.date_from, a.date_to)
    a.status = "approved" if approve else "rejected"
    a.answer = (answer or "").strip()[:2000]
    a.decided_by, a.decided_at = actor[:100], clock.now_utc()


def cancel(db: Session, a: Absence, actor: str, by_employee: bool) -> None:
    """Pracownik anuluje tylko swoj wniosek, ktory czeka; szef rowniez zaakceptowany (zapis zostaje)."""
    if by_employee and a.status != "pending":
        raise EmployeeError("Zaakceptowany wniosek może cofnąć tylko szef.")
    if a.status not in ACTIVE_STATUSES:
        raise EmployeeError("Ten wniosek jest już zamknięty.")
    _check_open(db, a.company_id, a.date_from, a.date_to)
    a.status = "cancelled"
    a.decided_by, a.decided_at = actor[:100], clock.now_utc()


def _fix_krew(db: Session, a: Absence, start: dt.date, end: dt.date) -> dt.date:
    if a.kind == "krwiodawstwo" and start == end and not a.hours and settings(db, a.company_id)["krew_dni"] == 2:
        return start + dt.timedelta(days=1)
    return end


def reschedule(db: Session, a: Absence, start: dt.date, end: dt.date, actor: str, by_employee: bool,
               note: str = "") -> AbsenceChange:
    """Nowe daty wniosku, ktory czeka na decyzje (pracownik albo szef, np. w czasie rozmowy). Wniosek dalej czeka;
    stare i nowe daty zostaja w historii."""
    if a.status != "pending":
        raise EmployeeError("Daty zmienia się tylko we wniosku, który czeka na decyzję. Przy zaakceptowanym "
                            "pracownik prosi o zmianę dat.")
    end = _fix_krew(db, a, start, end)
    if (start, end) == (a.date_from, a.date_to):
        raise EmployeeError("Daty są takie same jak we wniosku.")
    _check_open(db, a.company_id, a.date_from, a.date_to)
    days = validate(db, a.employee, a.kind, start, end, a.hours, by_employee, skip_id=a.id)
    ch = AbsenceChange(company_id=a.company_id, absence_id=a.id, old_from=a.date_from, old_to=a.date_to,
                       new_from=start, new_to=end, status="done", note=(note or "").strip()[:500], by=actor[:100])
    a.date_from, a.date_to, a.days = start, end, days
    a.changes.append(ch)
    db.flush()
    return ch


def ask_change(db: Session, a: Absence, start: dt.date, end: dt.date, note: str, actor: str) -> None:
    """Pracownik prosi o zmiane dat zaakceptowanej nieobecnosci. Do decyzji szefa obowiazuja stare daty."""
    if a.status != "approved":
        raise EmployeeError("O zmianę dat prosi się przy zaakceptowanej nieobecności; wniosek, który czeka, "
                            "zmieniasz od razu.")
    if a.change_from is not None:
        raise EmployeeError("Prośba o zmianę dat już czeka na decyzję szefa.")
    end = _fix_krew(db, a, start, end)
    if (start, end) == (a.date_from, a.date_to):
        raise EmployeeError("Daty są takie same jak teraz.")
    _check_open(db, a.company_id, a.date_from, a.date_to)
    validate(db, a.employee, a.kind, start, end, a.hours, True, skip_id=a.id)
    a.change_from, a.change_to, a.change_note = start, end, (note or "").strip()[:500]
    db.flush()


def decide_change(db: Session, a: Absence, approve: bool, answer: str, actor: str) -> AbsenceChange:
    """Szef przyjmuje albo odrzuca prosbe o zmiane dat (odrzucenie: zostaja stare daty)."""
    if a.change_from is None or a.change_to is None:
        raise EmployeeError("Nie ma prośby o zmianę dat.")
    start, end = a.change_from, a.change_to
    ch = AbsenceChange(company_id=a.company_id, absence_id=a.id, old_from=a.date_from, old_to=a.date_to,
                       new_from=start, new_to=end, status="done" if approve else "rejected",
                       note=(a.change_note + (f" · Szef: {answer.strip()}" if answer.strip() else ""))[:500],
                       by=actor[:100])
    if approve:
        if a.status != "approved":
            raise EmployeeError("Ta nieobecność nie jest już zaakceptowana.")
        _check_open(db, a.company_id, a.date_from, a.date_to)
        a.days = validate(db, a.employee, a.kind, start, end, a.hours, False, skip_id=a.id)
        a.date_from, a.date_to = start, end
    a.change_from = a.change_to = None
    a.change_note = ""
    a.changes.append(ch)
    db.flush()
    return ch


def withdraw_change(db: Session, a: Absence, actor: str) -> None:
    if a.change_from is None or a.change_to is None:
        raise EmployeeError("Nie ma prośby o zmianę dat.")
    a.changes.append(AbsenceChange(company_id=a.company_id, absence_id=a.id, old_from=a.date_from, old_to=a.date_to,
                                   new_from=a.change_from, new_to=a.change_to, status="cancelled",
                                   note=a.change_note, by=actor[:100]))
    a.change_from = a.change_to = None
    a.change_note = ""
    db.flush()


def change_requests(db: Session, company_id: int) -> list[Absence]:
    return list(db.scalars(select(Absence).where(Absence.company_id == company_id, Absence.change_from.is_not(None),
                                                 Absence.status == "approved").order_by(Absence.date_from)))


def span(start: dt.date, end: dt.date) -> str:
    return f"{start:%d.%m.%Y}" if start == end else f"{start:%d.%m}–{end:%d.%m.%Y}"


def describe(a: Absence) -> str:
    k = KINDS.get(a.kind)
    when = (f"{a.date_from:%d.%m.%Y}" if a.date_from == a.date_to else f"{a.date_from:%d.%m}–{a.date_to:%d.%m.%Y}")
    size = f"{a.hours} h" if a.hours else f"{a.days} {'dzień' if a.days == 1 else 'dni'} rob."
    return f"{k.label if k else a.kind}, {when} ({size})"


# ------------------------------------------------------------------ czas pracy

def open_entry(db: Session, e: Employee) -> TimeEntry | None:
    return db.scalar(select(TimeEntry).where(TimeEntry.employee_id == e.id, TimeEntry.end_at.is_(None),
                                             TimeEntry.deleted.is_(False)).order_by(TimeEntry.id.desc()).limit(1))


def entries(db: Session, e: Employee, start: dt.date, end: dt.date, with_deleted: bool = False) -> list[TimeEntry]:
    cond = [TimeEntry.employee_id == e.id, TimeEntry.day >= start, TimeEntry.day <= end]
    if not with_deleted:
        cond.append(TimeEntry.deleted.is_(False))
    return list(db.scalars(select(TimeEntry).where(*cond).order_by(TimeEntry.day, TimeEntry.start_at)))


def _snap(t: TimeEntry) -> dict:
    return {"dzien": t.day.isoformat(), "od": t.start_at.strftime("%H:%M"),
            "do": t.end_at.strftime("%H:%M") if t.end_at else "", "przerwa": t.break_minutes or 0,
            "uwagi": t.note or "", "usuniety": bool(t.deleted)}


def _overlaps(db: Session, e: Employee, start: dt.datetime, end: dt.datetime | None, skip_id: int | None) -> bool:
    cond = [TimeEntry.employee_id == e.id, TimeEntry.deleted.is_(False),
            TimeEntry.day >= start.date() - dt.timedelta(days=1), TimeEntry.day <= start.date() + dt.timedelta(days=1)]
    if skip_id:
        cond.append(TimeEntry.id != skip_id)
    stop = end or start + dt.timedelta(minutes=1)
    for t in db.scalars(select(TimeEntry).where(*cond)):
        t_end = t.end_at or clock.now_local()
        if t.start_at < stop and start < t_end:
            return True
    return False


def _build(day: dt.date, start: str, end: str, brk: str) -> tuple[dt.datetime, dt.datetime, int]:
    s = dt.datetime.combine(day, _time(start, "Godzina rozpoczęcia"))
    f = dt.datetime.combine(day, _time(end, "Godzina zakończenia"))
    if f <= s:  # praca przez polnoc
        f += dt.timedelta(days=1)
    if (f - s) > dt.timedelta(hours=24):
        raise EmployeeError("Jeden wpis może trwać najwyżej 24 godziny.")
    try:
        b = int((brk or "0").strip() or 0)
    except ValueError:
        raise EmployeeError("Przerwę wpisz w minutach, np. 30.")
    if b < 0 or b >= (f - s).total_seconds() // 60:
        raise EmployeeError("Przerwa nie może być dłuższa niż czas pracy.")
    return s, f, b


def start_work(db: Session, e: Employee, actor: str) -> TimeEntry:
    if e.no_hours:
        raise EmployeeError("Dla Twojej umowy nie ewidencjonuje się godzin pracy.")
    if open_entry(db, e) is not None:
        raise EmployeeError("Praca jest już rozpoczęta. Kliknij „Kończę pracę”, gdy skończysz.")
    now = clock.now_local().replace(second=0, microsecond=0)
    _check_open(db, e.company_id, now.date(), now.date())
    if _overlaps(db, e, now, None, None):
        raise EmployeeError("O tej godzinie masz już wpis czasu pracy.")
    t = TimeEntry(company_id=e.company_id, employee_id=e.id, day=now.date(), start_at=now, source="pracownik",
                  created_by=actor[:100])
    db.add(t)
    db.flush()
    return t


def stop_work(db: Session, e: Employee) -> TimeEntry:
    t = open_entry(db, e)
    if t is None:
        raise EmployeeError("Nie ma rozpoczętej pracy.")
    now = clock.now_local().replace(second=0, microsecond=0)
    if now <= t.start_at:
        now = t.start_at + dt.timedelta(minutes=1)
    if now - t.start_at > dt.timedelta(hours=24):
        raise EmployeeError("Rozpoczęta praca trwa ponad 24 godziny. Poproś szefa o poprawkę wpisu.")
    t.end_at = now
    return t


def add_entry(db: Session, e: Employee, day: dt.date, start: str, end: str, brk: str, note: str, actor: str,
              by_employee: bool, reason: str = "") -> TimeEntry:
    if e.no_hours:
        raise EmployeeError("Dla tej umowy nie ewidencjonuje się godzin pracy (art. 149 § 2 KP).")
    if by_employee and day > clock.today_local():
        raise EmployeeError("Czas pracy wpisuje się po fakcie, nie na przyszłość.")
    if not by_employee and not reason.strip():
        raise EmployeeError("Wpisz powód dodania wpisu (zostaje w historii).")
    _check_open(db, e.company_id, day, day)
    s, f, b = _build(day, start, end, brk)
    if _overlaps(db, e, s, f, None):
        raise EmployeeError("Ten czas nakłada się na inny wpis tego dnia.")
    t = TimeEntry(company_id=e.company_id, employee_id=e.id, day=day, start_at=s, end_at=f, break_minutes=b,
                  note=(note or "").strip()[:300], source="pracownik" if by_employee else "szef",
                  created_by=actor[:100])
    db.add(t)
    db.flush()
    if not by_employee:
        db.add(TimeEntryChange(company_id=e.company_id, entry_id=t.id, at=clock.now_utc(), by=actor[:100],
                               reason=reason.strip()[:300], before="", after=json.dumps(_snap(t), ensure_ascii=False)))
    return t


def edit_entry(db: Session, t: TimeEntry, start: str, end: str, brk: str, note: str, reason: str, actor: str) -> None:
    """Poprawka szefa: wymaga powodu, zapisuje stan przed i po."""
    if not reason.strip():
        raise EmployeeError("Wpisz powód poprawki (zostaje w historii).")
    if t.deleted:
        raise EmployeeError("Ten wpis jest usunięty.")
    _check_open(db, t.company_id, t.day, t.day)
    before = _snap(t)
    s, f, b = _build(t.day, start, end, brk) if end.strip() else (
        dt.datetime.combine(t.day, _time(start, "Godzina rozpoczęcia")), None, 0)
    from .models import Employee as _E  # noqa: F401  (relacja przez employee_id)
    emp = db.get(Employee, t.employee_id)
    if _overlaps(db, emp, s, f, t.id):
        raise EmployeeError("Ten czas nakłada się na inny wpis tego dnia.")
    t.start_at, t.end_at, t.break_minutes, t.note = s, f, b, (note or "").strip()[:300]
    after = _snap(t)
    if after == before:
        raise EmployeeError("Nic się nie zmieniło.")
    db.add(TimeEntryChange(company_id=t.company_id, entry_id=t.id, at=clock.now_utc(), by=actor[:100],
                           reason=reason.strip()[:300], before=json.dumps(before, ensure_ascii=False),
                           after=json.dumps(after, ensure_ascii=False)))


def delete_entry(db: Session, t: TimeEntry, reason: str, actor: str) -> None:
    if not reason.strip():
        raise EmployeeError("Wpisz powód usunięcia (zostaje w historii).")
    if t.deleted:
        return
    _check_open(db, t.company_id, t.day, t.day)
    before = _snap(t)
    t.deleted = True
    db.add(TimeEntryChange(company_id=t.company_id, entry_id=t.id, at=clock.now_utc(), by=actor[:100],
                           reason=reason.strip()[:300], before=json.dumps(before, ensure_ascii=False),
                           after=json.dumps(_snap(t), ensure_ascii=False)))


def changes(db: Session, company_id: int, employee_id: int, start: dt.date | None = None,
            end: dt.date | None = None) -> list[dict]:
    cond = [TimeEntry.employee_id == employee_id, TimeEntryChange.company_id == company_id]
    if start:
        cond.append(TimeEntry.day >= start)
    if end:
        cond.append(TimeEntry.day <= end)
    rows = db.execute(select(TimeEntryChange, TimeEntry.day).join(TimeEntry, TimeEntry.id == TimeEntryChange.entry_id)
                      .where(*cond).order_by(TimeEntryChange.at.desc(), TimeEntryChange.id.desc())).all()
    out = []
    for ch, day in rows:
        try:
            before = json.loads(ch.before) if ch.before else None
            after = json.loads(ch.after) if ch.after else None
        except ValueError:
            before = after = None
        out.append({"at": ch.at, "by": ch.by, "reason": ch.reason, "day": day, "before": before, "after": after})
    return out


def _night(s: dt.datetime, f: dt.datetime, night_from: int) -> int:
    """Minuty w porze nocnej (8 godzin od night_from, np. 22:00-6:00)."""
    total = 0
    d = s.date() - dt.timedelta(days=1)
    while d <= f.date():
        a = dt.datetime.combine(d, dt.time(night_from))
        b = a + dt.timedelta(hours=8)
        lo, hi = max(s, a), min(f, b)
        if hi > lo:
            total += int((hi - lo).total_seconds() // 60)
        d += dt.timedelta(days=1)
    return total


def _holiday_minutes(s: dt.datetime, f: dt.datetime) -> int:
    """Minuty w niedziele i swieta."""
    total = 0
    d = s.date()
    while d <= f.date():
        if d.weekday() == 6 or swieta.holiday_name(d):
            a = dt.datetime.combine(d, dt.time(0))
            lo, hi = max(s, a), min(f, a + dt.timedelta(days=1))
            if hi > lo:
                total += int((hi - lo).total_seconds() // 60)
        d += dt.timedelta(days=1)
    return total


def month_view(db: Session, e: Employee, year: int, month: int, night_from: int | None = None) -> dict:
    """Miesiac pracownika dzien po dniu: wpisy, nieobecnosci, swieta, norma, nadgodziny, noc, niedziele/swieta."""
    first, last = swieta.month_bounds(year, month)
    if night_from is None:
        night_from = settings(db, e.company_id)["noc_od"]
    rows = entries(db, e, first, last)
    absn = [a for a in absences(db, e.company_id, employee_id=e.id, start=first, end=last)
            if a.status in ("approved", "pending")]
    corr = {c.day: c for c in db.scalars(select(TimeCorrection).where(
        TimeCorrection.employee_id == e.id, TimeCorrection.day >= first, TimeCorrection.day <= last))}
    norm_day = e.daily_minutes or 480
    equiv = (e.work_system or "podstawowy") == "rownowazny"
    days, tot = [], {"worked": 0, "norm": 0, "over": 0, "night": 0, "holiday": 0, "absent_days": 0, "open": 0}
    by_kind: dict[str, int] = {}
    for d in swieta.days(first, last):
        day_rows = [t for t in rows if t.day == d]
        worked = sum(t.minutes for t in day_rows)
        night = sum(_night(t.start_at, t.end_at, night_from) for t in day_rows if t.end_at)
        hol = sum(_holiday_minutes(t.start_at, t.end_at) for t in day_rows if t.end_at)
        work = swieta.is_workday(d)
        ab = [a for a in absn if a.date_from <= d <= a.date_to and (work or a.kind in ("l4", "bezplatny"))]
        approved = [a for a in ab if a.status == "approved"]
        norm = norm_day if work else 0
        if approved and work:
            if approved[0].hours:
                norm = max(0, norm - approved[0].hours * 60)
            else:
                norm = 0
                tot["absent_days"] += 1
                by_kind[approved[0].kind] = by_kind.get(approved[0].kind, 0) + 1
        if equiv:  # rownowazny: w dniu liczy sie dopiero to, co ponad 12 h; reszta rozliczana w miesiacu
            over = max(0, worked - max(norm, EQUIV_MAX_DAY)) if day_rows else 0
        else:
            over = max(0, worked - norm) if day_rows else 0
        tot["worked"] += worked
        tot["norm"] += norm
        tot["over"] += over
        tot["night"] += night
        tot["holiday"] += hol
        tot["open"] += sum(1 for t in day_rows if t.end_at is None)
        days.append({"date": d, "rows": day_rows, "worked": worked, "norm": norm, "over": over, "night": night,
                     "holiday_minutes": hol, "workday": work, "holiday": swieta.holiday_name(d),
                     "sunday": d.weekday() == 6, "saturday": d.weekday() == 5, "absences": ab,
                     "correction": corr.get(d)})
    if equiv:  # nadgodziny ponad wymiar miesiaca (bez tego, co juz policzone ponad 12 h w dniu)
        tot["over"] = max(tot["over"], tot["worked"] - tot["norm"])
    mn = swieta.month_norm(year, month, norm_day)
    return {"employee": e, "equiv": equiv, "year": year, "month": month, "first": first, "last": last, "days": days, "tot": tot,
            "by_kind": by_kind, "norm_month": mn, "closed": is_closed(db, e.company_id, year, month),
            "night_from": night_from}


def hm(minutes: int | None) -> str:
    """Minuty jako "7:45"."""
    m = int(minutes or 0)
    return f"{m // 60}:{m % 60:02d}"


def overview(db: Session, company_id: int, year: int, month: int) -> list[dict]:
    st = settings(db, company_id)
    out = []
    first, last = swieta.month_bounds(year, month)
    for e in db.scalars(select(Employee).where(Employee.company_id == company_id, or_(
            Employee.active.is_(True), and_(Employee.ended_on.is_not(None), Employee.ended_on >= first)))
            .order_by(Employee.last_name, Employee.first_name)):
        v = month_view(db, e, year, month, st["noc_od"])
        out.append({"e": e, "tot": v["tot"], "by_kind": v["by_kind"],
                    "corrections": sum(1 for d in v["days"] if d["correction"] and d["correction"].status == "open")})
    return out


def overview_csv(db: Session, company_id: int, year: int, month: int) -> bytes:
    from .reports import _csv

    lines = []
    for r in overview(db, company_id, year, month):
        t = r["tot"]
        lines.append([r["e"].name, r["e"].position, hm(t["worked"]), hm(t["norm"]), hm(t["over"]), hm(t["night"]),
                      hm(t["holiday"]), r["by_kind"].get("wypoczynkowy", 0) + r["by_kind"].get("na_zadanie", 0),
                      r["by_kind"].get("l4", 0), r["by_kind"].get("nieusprawiedliwiona", 0),
                      t["absent_days"] - sum(r["by_kind"].get(k, 0) for k in ("wypoczynkowy", "na_zadanie", "l4",
                                                                              "nieusprawiedliwiona"))])
    return _csv(["Pracownik", "Stanowisko", "Przepracowano (h:min)", "Wymiar (h:min)", "Ponad normę (h:min)",
                 "Pora nocna (h:min)", "Niedziele i święta (h:min)", "Urlop wypoczynkowy (dni)", "L4 (dni)",
                 "Nieusprawiedliwione (dni)", "Inne nieobecności (dni)"], lines)


def team_calendar(db: Session, company_id: int, year: int, month: int, employee_id: int | None = None) -> dict:
    """Miesiac: siatka tygodni (wlasciciel 5.12: wiersz z 31 dniami byl nieczytelny) i lista nieobecnosci."""
    first, last = swieta.month_bounds(year, month)
    people = [e for e in db.scalars(select(Employee).where(Employee.company_id == company_id, or_(
        Employee.active.is_(True), and_(Employee.ended_on.is_not(None), Employee.ended_on >= first)))
        .order_by(Employee.last_name, Employee.first_name)) if not employee_id or e.id == employee_id]
    rows = absences(db, company_id, start=first, end=last)
    grid = []
    for e in people:
        mine = [a for a in rows if a.employee_id == e.id and a.status in ("approved", "pending")]
        cells = []
        for d in swieta.days(first, last):
            hit = next((a for a in mine if a.date_from <= d <= a.date_to), None)
            # Urlop nie obejmuje weekendow i swiat (nie zuzywa dni); L4 i bezplatny biegna kalendarzowo.
            if hit is not None and not swieta.is_workday(d) and hit.kind not in ("l4", "bezplatny"):
                hit = None
            cells.append(hit)
        grid.append({"e": e, "cells": cells})
    days = list(swieta.days(first, last))
    by_day: dict = {}
    for g in grid:
        for d, a in zip(days, g["cells"]):
            if a is not None:
                by_day.setdefault(d, []).append((g["e"], a))
    start = first - dt.timedelta(days=first.weekday())
    end = last + dt.timedelta(days=6 - last.weekday())
    span_days = [start + dt.timedelta(days=i) for i in range((end - start).days + 1)]
    weeks = [span_days[i:i + 7] for i in range(0, len(span_days), 7)]
    listed = sorted({id(a): a for g in grid for a in g["cells"] if a is not None}.values(),
                    key=lambda a: (a.date_from, a.employee.last_name, a.id))
    return {"days": days, "grid": grid, "first": first, "holidays": swieta.holidays(year), "weeks": weeks,
            "by_day": by_day, "list": listed, "kinds": sorted({a.kind for a in listed})}


def year_calendar(db: Session, company_id: int, year: int, employee_id: int | None = None) -> dict:
    """Rok do wgladu: dla kazdej osoby 12 wierszy (miesiace) x 31 kolumn (dni). Komorka: None (brak wpisu),
    False (dnia nie ma w miesiacu) albo nieobecnosc. Te same zasady co w widoku miesiaca (urlop bez weekendow
    i swiat, L4 i bezplatny kalendarzowo). Do tego suma dni wg rodzaju (dni zaznaczone w kalendarzu)."""
    first, last = dt.date(year, 1, 1), dt.date(year, 12, 31)
    cond = [Employee.company_id == company_id, or_(Employee.active.is_(True),
                                                   and_(Employee.ended_on.is_not(None), Employee.ended_on >= first))]
    if employee_id:
        cond.append(Employee.id == employee_id)
    people = list(db.scalars(select(Employee).where(*cond).order_by(Employee.last_name, Employee.first_name)))
    rows = [a for a in absences(db, company_id, start=first, end=last) if a.status in ("approved", "pending")]
    out = []
    for e in people:
        mine = [a for a in rows if a.employee_id == e.id]
        months, totals = [], {}
        for mo in range(1, 13):
            cells = []
            for day in range(1, 32):
                try:
                    d = dt.date(year, mo, day)
                except ValueError:
                    cells.append((None, False))
                    continue
                hit = next((a for a in mine if a.date_from <= d <= a.date_to), None)
                if hit is not None and not swieta.is_workday(d) and hit.kind not in ("l4", "bezplatny"):
                    hit = None
                if hit is not None and not hit.hours:
                    totals[hit.kind] = totals.get(hit.kind, 0) + 1
                cells.append((d, hit))
            months.append(cells)
        grids = []
        for mo in range(1, 13):
            mfirst, mlast = swieta.month_bounds(year, mo)
            start = mfirst - dt.timedelta(days=mfirst.weekday())
            hits = {d: a for d, a in months[mo - 1] if d}
            weeks, d = [], start
            while d <= mlast:
                weeks.append([(x, hits.get(x)) if x.month == mo else (None, None)
                              for x in (d + dt.timedelta(days=i) for i in range(7))])
                d += dt.timedelta(days=7)
            grids.append(weeks)
        out.append({"e": e, "months": months, "grids": grids, "totals": totals,
                    "hours": sum(a.hours for a in mine if a.hours)})
    return {"people": out, "holidays": swieta.holidays(year)}


def month_arg(v: str) -> tuple[int, int]:
    """'2026-12' -> (2026, 12); zle albo puste = biezacy miesiac."""
    today = clock.today_local()
    try:
        y, m = (int(x) for x in (v or "").split("-")[:2])
        if 2000 <= y <= 2100 and 1 <= m <= 12:
            return y, m
    except ValueError:
        pass
    return today.year, today.month


def month_shift(y: int, m: int, delta: int) -> str:
    i = y * 12 + (m - 1) + delta
    return f"{i // 12}-{i % 12 + 1:02d}"


MONTHS = ["styczeń", "luty", "marzec", "kwiecień", "maj", "czerwiec", "lipiec", "sierpień", "wrzesień",
          "październik", "listopad", "grudzień"]
DAYS_SHORT = ["pn", "wt", "śr", "cz", "pt", "sb", "nd"]


def pending_count(db: Session, company_id: int) -> int:
    return (db.scalar(select(func.count(Absence.id)).where(Absence.company_id == company_id,
                                                          Absence.status == "pending")) or 0) + \
        (db.scalar(select(func.count(TimeCorrection.id)).where(TimeCorrection.company_id == company_id,
                                                               TimeCorrection.status == "open")) or 0) + \
        (db.scalar(select(func.count(Absence.id)).where(Absence.company_id == company_id, Absence.status == "approved",
                                                        Absence.change_from.is_not(None))) or 0)


def today_status(db: Session, company_id: int, today: dt.date) -> dict[int, str]:
    """Na liscie pracownikow: kto dzis pracuje (od ktorej), kto jest nieobecny."""
    out: dict[int, str] = {}
    for a in db.scalars(select(Absence).where(Absence.company_id == company_id, Absence.status == "approved",
                                              Absence.date_from <= today, Absence.date_to >= today)):
        out[a.employee_id] = KINDS[a.kind].label if a.kind in KINDS else a.kind
    for t in db.scalars(select(TimeEntry).where(TimeEntry.company_id == company_id, TimeEntry.day == today,
                                                TimeEntry.deleted.is_(False)).order_by(TimeEntry.start_at)):
        if t.employee_id not in out:
            out[t.employee_id] = (f"w pracy od {t.start_at:%H:%M}" if t.end_at is None
                                  else f"pracował(a) {t.start_at:%H:%M}–{t.end_at:%H:%M}")
    return out


def user_for_new_account(db: Session, e: Employee, org_id: int, email: str, password: str) -> User:
    """Konto "Pracownik" do panelu: login = e-mail, haslo startowe do zmiany przy pierwszym logowaniu."""
    from . import password as pw
    from .users import EMAIL_RE, _email_taken

    email = (email or "").strip().lower()
    if not EMAIL_RE.match(email) or len(email) > 80:
        raise EmployeeError("Podaj poprawny adres e-mail: to będzie login pracownika.")
    if _email_taken(db, email):
        raise EmployeeError("Ten adres e-mail ma już konto w Sygnavo.")
    if len(password) < pw.MIN_LEN:
        raise EmployeeError(f"Hasło startowe musi mieć co najmniej {pw.MIN_LEN} znaków.")
    u = User(organisation_id=org_id, login=email, name=e.name[:200], email=email, role="pracownik",
             password_hash=pw.hash_password(password), must_change_password=True)
    db.add(u)
    db.flush()
    e.user_id = u.id
    if not e.email:
        e.email = email
    return u


# ------------------------------------------------------------------ potwierdzenie godzin przez pracownika

def confirmation(db: Session, e: Employee, year: int, month: int):
    """Ostatnie potwierdzenie miesiaca przez pracownika (albo None)."""
    from .models import MonthConfirmation
    return db.scalar(select(MonthConfirmation).where(MonthConfirmation.employee_id == e.id,
                                                     MonthConfirmation.company_id == e.company_id,
                                                     MonthConfirmation.year == year, MonthConfirmation.month == month)
                     .order_by(MonthConfirmation.id.desc()).limit(1))


def confirmations(db: Session, company_id: int, year: int, month: int) -> dict:
    """employee_id -> ostatnie potwierdzenie miesiaca."""
    from .models import MonthConfirmation
    out: dict = {}
    for c in db.scalars(select(MonthConfirmation).where(MonthConfirmation.company_id == company_id,
                                                        MonthConfirmation.year == year, MonthConfirmation.month == month)
                        .order_by(MonthConfirmation.id)):
        out[c.employee_id] = c
    return out


MAX_SIGNATURE = 300_000


def signature_png(data_url: str) -> bytes:
    """Podpis palcem z przegladarki (canvas.toDataURL). Tylko PNG, najwyzej 300 kB."""
    import base64
    head = "data:image/png;base64,"
    if not data_url.startswith(head):
        raise EmployeeError("Podpisz się palcem w ramce.")
    try:
        raw = base64.b64decode(data_url[len(head):], validate=True)
    except ValueError:
        raise EmployeeError("Podpis nie zapisał się. Spróbuj jeszcze raz.")
    if not raw.startswith(b"\x89PNG\r\n\x1a\n") or len(raw) > MAX_SIGNATURE:
        raise EmployeeError("Podpis nie zapisał się. Spróbuj jeszcze raz.")
    return raw
