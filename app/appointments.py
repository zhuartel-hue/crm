"""Modul Wizyty i grafik (salony, gabinety): osoby i gabinety, godziny pracy, wizyty, kolizje, widok dnia, faktura.

Wszystko w zakresie jednej firmy (company_id). Godziny sa lokalne (czas Warszawy), jak w Zadaniach.
Kolizja: ta sama osoba albo ten sam gabinet w nakladajacym sie czasie (wizyty odwolane sie nie licza).
"""
from __future__ import annotations

import datetime as dt
import json
import re
from zoneinfo import ZoneInfo
from decimal import Decimal, InvalidOperation

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from .models import (APPOINTMENT_STATUSES, RESOURCE_COLORS, Appointment, AppointmentItem, Contractor, Product,
                     Resource, ResourceAbsence)

DAYS = ["pon", "wt", "śr", "czw", "pt", "sob", "nd"]
DAYS_FULL = ["poniedziałek", "wtorek", "środa", "czwartek", "piątek", "sobota", "niedziela"]
DEFAULT_MINUTES = 30
SLOT = 15  # minuty jednej kratki w widoku dnia
SLOT_PX = 22  # wysokosc kratki
ACTIVE = ("planned", "confirmed", "done", "no_show")  # odwolane nie blokuja terminu
MOVABLE = ("planned", "confirmed")  # przeciaganie w kalendarzu (odbyte, nieobecnosci i odwolane zostaja na miejscu)
WARSAW = ZoneInfo("Europe/Warsaw")


# Cena modulu Recepcja (wlasciciel 5.12.2026, wariant B): 49 zl netto miesiecznie za pierwsza osobe z grafiku,
# 29 zl za kazda kolejna, najwyzej 299 zl za firme (NIP). Gabinety i urzadzenia sa bezplatne.
RECEPTION_FIRST = Decimal("49")
RECEPTION_NEXT = Decimal("29")
RECEPTION_CAP = Decimal("299")


def reception_price(people: int) -> Decimal:
    """Miesieczna cena Recepcji dla jednej firmy z `people` aktywnymi specjalistami w grafiku."""
    if people <= 0:
        return Decimal("0")
    return min(RECEPTION_CAP, RECEPTION_FIRST + RECEPTION_NEXT * (people - 1))


def org_specialists(db: Session, org_id: int) -> list[int]:
    """Liczba aktywnych specjalistow (osob z grafiku) w kazdej firmie organizacji, ktora ich ma."""
    from sqlalchemy import func

    from . import tenancy
    from .models import Company

    with tenancy.scope(None):
        rows = db.execute(select(Resource.company_id, func.count(Resource.id))
                          .join(Company, Company.id == Resource.company_id)
                          .where(Company.organisation_id == org_id, Resource.kind == "person",
                                 Resource.active.is_(True))
                          .group_by(Resource.company_id).order_by(Resource.company_id)).all()
    return [n for _, n in rows if n]


def org_reception_price(db: Session, org_id: int) -> Decimal:
    return sum((reception_price(n) for n in org_specialists(db, org_id)), Decimal("0"))


def now_local() -> dt.datetime:
    """Teraz w czasie polskim (bez strefy, jak godziny wizyt). Serwer moze dzialac w UTC (blad z 4.12.2026:
    Wolne terminy proponowaly godziny, ktore juz minely)."""
    from . import clock  # jedno zrodlo czasu w programie (testy podmieniaja clock.now_local)
    return clock.now_local().replace(microsecond=0)


def today_local() -> dt.date:
    return now_local().date()


# ---------------------------------------------------------------- godziny pracy

def _hm(v: str) -> dt.time:
    h, m = v.strip().split(":")
    return dt.time(int(h), int(m))


def parse_range(v: str) -> tuple[dt.time, dt.time] | None:
    """'9:00-17:00' -> (9:00, 17:00); puste = wolne. ValueError przy blednym zapisie."""
    v = (v or "").strip().replace("–", "-").replace(" ", "")
    if not v:
        return None
    try:
        a, b = v.split("-")
        start, end = _hm(a), _hm(b)
    except (ValueError, TypeError):
        raise ValueError(f"Godziny pracy zapisz jak 9:00-17:00 (jest „{v}”).") from None
    if end <= start:
        raise ValueError(f"Koniec pracy musi być po początku ({v}).")
    return start, end


def hours_of(r: Resource) -> dict[int, str]:
    try:
        data = json.loads(r.hours or "{}")
    except ValueError:
        data = {}
    return {int(k): str(v) for k, v in data.items() if str(k).isdigit() and v}


def parse_ranges(v: str) -> list[tuple[dt.time, dt.time]]:
    """'9:00-13:00, 14:00-17:00' -> dwa zakresy (miedzy nimi przerwa); puste = wolne. ValueError przy bledzie."""
    parts = [x for x in re.split(r"[,;]", (v or "").replace("–", "-")) if x.strip()]
    out = sorted(r for r in (parse_range(x) for x in parts) if r)
    for (a0, a1), (b0, b1) in zip(out, out[1:]):
        if b0 < a1:
            raise ValueError(f"Godziny w jednym dniu nachodzą na siebie ({v}). Przerwę zapisz jak 9:00-13:00, 14:00-17:00.")
    return out


def day_ranges(r: Resource, day: dt.date) -> list[tuple[dt.time, dt.time]]:
    """Godziny pracy osoby w dniu tygodnia (kilka zakresow = przerwy miedzy nimi), bez urlopow."""
    try:
        return parse_ranges(hours_of(r).get(day.weekday(), ""))
    except ValueError:
        return []


def day_hours(r: Resource, day: dt.date) -> tuple[dt.time, dt.time] | None:
    """Poczatek i koniec dnia pracy (od pierwszego do ostatniego zakresu)."""
    rs = day_ranges(r, day)
    return (rs[0][0], rs[-1][1]) if rs else None


def breaks_of(ranges: list[tuple[dt.time, dt.time]]) -> list[tuple[dt.time, dt.time]]:
    return [(a[1], b[0]) for a, b in zip(ranges, ranges[1:])]


def absences(db: Session, company_id: int, start: dt.date, end: dt.date) -> dict[int, list[ResourceAbsence]]:
    """Urlopy i nieobecnosci osob w dniach [start, end] (wlacznie), wg osoby."""
    rows = db.scalars(select(ResourceAbsence).where(ResourceAbsence.company_id == company_id,
                                                    ResourceAbsence.date_from <= end, ResourceAbsence.date_to >= start)
                      .order_by(ResourceAbsence.date_from, ResourceAbsence.id))
    out: dict[int, list[ResourceAbsence]] = {}
    for x in rows:
        out.setdefault(x.resource_id, []).append(x)
    return out


def absence_on(absent: dict[int, list[ResourceAbsence]], rid: int | None, day: dt.date) -> ResourceAbsence | None:
    return next((x for x in absent.get(rid or 0, []) if x.date_from <= day <= x.date_to), None)


def available(r: Resource, day: dt.date, absent: dict[int, list[ResourceAbsence]]) -> list[tuple[dt.time, dt.time]]:
    """Kiedy osoba naprawde przyjmuje w tym dniu: godziny z grafiku bez przerw, pusto w urlopie."""
    return [] if absence_on(absent, r.id, day) else day_ranges(r, day)


def absence_list(db: Session, company_id: int, from_day: dt.date) -> list[ResourceAbsence]:
    """Urlopy w Grafiku: trwajace i przyszle (starsze nie sa potrzebne recepcji)."""
    return list(db.scalars(select(ResourceAbsence).where(ResourceAbsence.company_id == company_id,
                                                         ResourceAbsence.date_to >= from_day)
                           .order_by(ResourceAbsence.date_from, ResourceAbsence.id)))


def _hm_range(a: tuple[dt.time, dt.time]) -> str:
    return f"{a[0]:%H:%M}–{a[1]:%H:%M}"


def resources(db: Session, company_id: int, kind: str, active_only: bool = True) -> list[Resource]:
    cond = [Resource.company_id == company_id, Resource.kind == kind]
    if active_only:
        cond.append(Resource.active)
    return list(db.scalars(select(Resource).where(*cond).order_by(Resource.position, Resource.name, Resource.id)))


def own_resource(db: Session, company_id: int, rid, kind: str) -> Resource | None:
    r = db.get(Resource, int(rid)) if str(rid or "").isdigit() else None
    return r if r is not None and r.company_id == company_id and r.kind == kind else None


def save_resources(db: Session, company_id: int, form, kind: str) -> list[str]:
    """Zapis listy osob albo gabinetow z formularza ustawien. Zwraca nazwy nowych pozycji."""
    ids, names = form.getlist(f"{kind}_id"), form.getlist(f"{kind}_name")
    colors, actives = form.getlist(f"{kind}_color"), set(form.getlist(f"{kind}_active"))
    added = []
    for i, name in enumerate(names):
        name = (name or "").strip()[:120]
        rid = ids[i] if i < len(ids) else ""
        r = own_resource(db, company_id, rid, kind) if rid else None
        if r is None and not name:
            continue
        if not name:
            raise ValueError("Każda osoba i każdy gabinet musi mieć nazwę.")
        if r is None:
            used = {x.color for x in resources(db, company_id, kind, active_only=False)}
            r = Resource(company_id=company_id, kind=kind, name=name, hours="", active=True,
                         color=next((c for c in RESOURCE_COLORS if c not in used), RESOURCE_COLORS[0]),
                         position=len(resources(db, company_id, kind, active_only=False)))
            db.add(r)
            added.append(name)
        r.name = name
        color = colors[i] if i < len(colors) else ""
        if color and color.startswith("#") and len(color) in (4, 7):
            r.color = color
        if rid:
            r.active = rid in actives
        if kind == "person":
            hours = {}
            for d in range(7):
                v = (form.get(f"{kind}_h_{rid or 'new' + str(i)}_{d}") or "").strip()
                if parse_ranges(v):
                    hours[str(d)] = ", ".join(x.strip().replace(" ", "") for x in re.split(r"[,;]", v) if x.strip())
            r.hours = json.dumps(hours) if hours else ""
    return added


# ---------------------------------------------------------------- uslugi

def services(db: Session, company_id: int) -> list[Product]:
    return list(db.scalars(select(Product).where(Product.company_id == company_id, Product.active,
                                                 Product.is_service).order_by(Product.name)))


def products_for_sale(db: Session, company_id: int) -> list[Product]:
    """Uslugi najpierw, potem towary (np. kosmetyk sprzedany przy wizycie)."""
    return list(db.scalars(select(Product).where(Product.company_id == company_id, Product.active)
                           .order_by(Product.is_service.desc(), Product.name)))


def _price(v) -> Decimal | None:
    v = (v or "").strip().replace(" ", "").replace(",", ".")
    if not v:
        return None
    try:
        return Decimal(v).quantize(Decimal("0.01"))
    except InvalidOperation:
        raise ValueError(f"Sprawdź cenę „{v}”.") from None


# ---------------------------------------------------------------- wizyty

def overlapping(db: Session, a: Appointment) -> list[Appointment]:
    """Inne wizyty tej osoby albo tego gabinetu w tym samym czasie."""
    who = []
    if a.staff_id:
        who.append(Appointment.staff_id == a.staff_id)
    if a.room_id:
        who.append(Appointment.room_id == a.room_id)
    if not who or a.status == "cancelled":
        return []
    cond = [Appointment.company_id == a.company_id, Appointment.status.in_(ACTIVE), or_(*who),
            Appointment.start_at < a.end_at, Appointment.end_at > a.start_at]
    if a.id:
        cond.append(Appointment.id != a.id)
    return list(db.scalars(select(Appointment).where(*cond).order_by(Appointment.start_at)))


def apply_form(db: Session, a: Appointment, form) -> None:
    """Przepisuje formularz do wizyty. ValueError z komunikatem dla uzytkownika (wtedy nic nie jest zapisane)."""
    cid = form.get("contractor_id") or ""
    c = db.get(Contractor, int(cid)) if cid.isdigit() else None
    a.contractor_id = c.id if c is not None and c.company_id == a.company_id else None
    staff = own_resource(db, a.company_id, form.get("staff_id"), "person")
    room = own_resource(db, a.company_id, form.get("room_id"), "room")
    a.staff_id, a.room_id = (staff.id if staff else None), (room.id if room else None)
    a.notes = (form.get("notes") or "").strip()
    status = form.get("status") or a.status or "planned"
    a.status = status if status in APPOINTMENT_STATUSES else "planned"

    # Uslugi: wiersze item_product / item_name / item_price / item_minutes / item_qty.
    prods, names = form.getlist("item_product"), form.getlist("item_name")
    prices, mins, qtys = form.getlist("item_price"), form.getlist("item_minutes"), form.getlist("item_qty")
    items: list[AppointmentItem] = []
    for i in range(max(len(prods), len(names))):
        pid = prods[i] if i < len(prods) else ""
        p = db.get(Product, int(pid)) if str(pid).isdigit() else None
        if p is not None and p.company_id != a.company_id:
            p = None
        name = ((names[i] if i < len(names) else "") or (p.name if p else "")).strip()[:300]
        if not name:
            continue
        price = _price(prices[i] if i < len(prices) else "")
        if price is None and p is not None:
            price = p.price_gross
        try:
            m = int((mins[i] if i < len(mins) else "") or (p.duration_minutes if p and p.is_service else 0) or 0)
            q = int((qtys[i] if i < len(qtys) else "") or 1)
        except ValueError:
            raise ValueError("Czas i ilość wpisz liczbą.") from None
        items.append(AppointmentItem(position=len(items) + 1, product_id=p.id if p else None, name=name,
                                     quantity=max(1, q), price_gross=price, vat_rate=p.vat_rate if p else "23",
                                     minutes=max(0, m)))

    try:
        day = dt.date.fromisoformat(form.get("day") or "")
        start = dt.datetime.combine(day, _hm(form.get("time") or ""))
    except (ValueError, TypeError):
        raise ValueError("Podaj dzień i godzinę wizyty.") from None
    dur = form.get("duration") or ""
    try:
        minutes = int(dur) if dur.strip() else (sum(i.minutes * i.quantity for i in items) or DEFAULT_MINUTES)
    except ValueError:
        raise ValueError("Czas trwania wpisz w minutach.") from None
    if minutes < 5 or minutes > 12 * 60:
        raise ValueError("Wizyta może trwać od 5 minut do 12 godzin.")
    a.start_at, a.end_at = start, start + dt.timedelta(minutes=minutes)
    if a.contractor_id is None and not items:
        raise ValueError("Wybierz klienta albo usługę.")
    a.items = items


def conflict_message(rows: list[Appointment], a: Appointment) -> str:
    x = rows[0]
    who = x.staff.name if x.staff_id and x.staff_id == a.staff_id and x.staff else (x.room.name if x.room else "")
    client = x.contractor.label if x.contractor else x.title
    return (f"Termin zajęty: {who} ma o {x.start_at:%H:%M}–{x.end_at:%H:%M} wizytę „{client}”. "
            "Zmień godzinę, osobę albo gabinet.")


def outside_hours(a: Appointment, db: Session | None = None) -> str:
    """Ostrzezenie (bez blokady), gdy wizyta wypada poza godzinami pracy osoby, w przerwie albo w urlopie."""
    if not a.staff or a.status == "cancelled":
        return ""
    day = a.start_at.date()
    if db is not None:
        x = absence_on(absences(db, a.company_id, day, day), a.staff_id, day)
        if x is not None:
            return f"{a.staff.name} ma wtedy {x.kind_label} ({x.date_from:%d.%m}–{x.date_to:%d.%m})."
    rs = day_ranges(a.staff, day)
    if not rs:
        return f"{a.staff.name} nie pracuje w {DAYS_FULL[a.start_at.weekday()]} wg grafiku."
    h = (rs[0][0], rs[-1][1])
    if a.start_at.time() < h[0] or a.end_at.time() > h[1] or a.end_at.date() != a.start_at.date():
        return f"Wizyta wychodzi poza godziny pracy: {a.staff.name} pracuje {h[0]:%H:%M}–{h[1]:%H:%M}."
    if not any(r0 <= a.start_at.time() and a.end_at.time() <= r1 for r0, r1 in rs):
        gap = ", ".join(_hm_range(b) for b in breaks_of(rs))
        return f"Wizyta wypada w przerwie: {a.staff.name} ma przerwę {gap}."
    return ""


def in_range(db: Session, company_id: int, start: dt.date, end: dt.date) -> list[Appointment]:
    a, b = dt.datetime.combine(start, dt.time()), dt.datetime.combine(end, dt.time())
    return list(db.scalars(select(Appointment).where(Appointment.company_id == company_id, Appointment.start_at < b,
                                                     Appointment.end_at > a)
                           .order_by(Appointment.start_at, Appointment.id)))


def for_contractor(db: Session, company_id: int, contractor_id: int, limit: int = 50) -> list[Appointment]:
    return list(db.scalars(select(Appointment).where(Appointment.company_id == company_id,
                                                     Appointment.contractor_id == contractor_id)
                           .order_by(Appointment.start_at.desc()).limit(limit)))


def day_view(db: Session, company_id: int, day: dt.date) -> dict:
    """Siatka dnia: kolumna na kazda aktywna osobe (+ 'bez osoby', gdy sa takie wizyty), kratki co 15 minut."""
    people = resources(db, company_id, "person")
    rows = in_range(db, company_id, day, day + dt.timedelta(days=1))
    start_h, end_h = 8, 18
    for p in people:
        h = day_hours(p, day)
        if h:
            start_h, end_h = min(start_h, h[0].hour), max(end_h, h[1].hour + (1 if h[1].minute else 0))
    for a in rows:
        s = a.start_at if a.start_at.date() == day else dt.datetime.combine(day, dt.time())
        e = a.end_at if a.end_at.date() == day else dt.datetime.combine(day, dt.time(23, 59))
        start_h, end_h = min(start_h, s.hour), max(end_h, e.hour + (1 if e.minute else 0))
    end_h = min(end_h, 24)
    t0 = dt.datetime.combine(day, dt.time(start_h))
    total = (end_h - start_h) * 60
    by_staff: dict[int | None, list[dict]] = {}
    for a in rows:
        s = max(a.start_at, t0)
        e = min(a.end_at, t0 + dt.timedelta(minutes=total))
        top = (s - t0).total_seconds() / 60 / SLOT * SLOT_PX
        height = max(SLOT_PX, (e - s).total_seconds() / 60 / SLOT * SLOT_PX - 2)
        by_staff.setdefault(a.staff_id, []).append(dict(a=a, top=round(top), height=round(height)))
    absent = absences(db, company_id, day, day)

    def band(a: dt.time, b: dt.time, label: str) -> dict:  # pasek przerwy/urlopu na kolumnie osoby
        top = (dt.datetime.combine(day, a) - t0).total_seconds() / 60 / SLOT * SLOT_PX
        return dict(top=max(0, round(top)), height=round((dt.datetime.combine(day, b) - dt.datetime.combine(day, a))
                                                         .total_seconds() / 60 / SLOT * SLOT_PX), label=label)

    cols = []
    for p in people:
        rs, off = day_ranges(p, day), absence_on(absent, p.id, day)
        bands = ([dict(top=0, height=total // SLOT * SLOT_PX, label=off.kind_label)] if off else
                 [band(a, b, "przerwa") for a, b in breaks_of(rs)])
        cols.append(dict(r=p, hours=(rs[0][0], rs[-1][1]) if rs else None, ranges=[] if off else rs,
                         breaks=breaks_of(rs), absence=off, bands=bands, items=by_staff.get(p.id, [])))
    if by_staff.get(None) or not people:
        cols.append(dict(r=None, hours=None, ranges=[], breaks=[], absence=None, bands=[], items=by_staff.get(None, [])))
    # Kratki: (godzina, czy pelna godzina, czy w godzinach pracy dla kazdej kolumny)
    slots = []
    for i in range(total // SLOT):
        t = (t0 + dt.timedelta(minutes=i * SLOT)).time()
        slots.append(dict(t=t, label=t.strftime("%H:%M") if t.minute == 0 else "", full=t.minute == 0))
    for c in cols:
        c["work"] = [any(a <= s["t"] < b for a, b in c["ranges"]) for s in slots]
    return dict(day=day, prev=day - dt.timedelta(days=1), next=day + dt.timedelta(days=1), cols=cols, slots=slots,
                start=f"{start_h:02d}:00", slot_min=SLOT,
                height=len(slots) * SLOT_PX, slot_px=SLOT_PX, title=f"{DAYS_FULL[day.weekday()]} {day:%d.%m.%Y}",
                count=sum(1 for a in rows if a.status != "cancelled"),
                total=sum((a.total_gross for a in rows if a.status in ("done", "confirmed", "planned")), Decimal("0")))


def invoice_data(a: Appointment, company_id: int) -> dict:
    """Dane do services.create_invoice_draft: nabywca z wizyty, pozycje z uslug (ceny brutto)."""
    items = []
    for i in a.items:
        it = dict(name=i.name, quantity=i.quantity, unit="usł." if i.product is None or i.product.is_service else
                  (i.product.unit or "szt."), vat_rate=i.vat_rate or "23")
        if i.product_id:
            it["product_id"] = i.product_id
        if i.price_gross is not None:
            it["unit_price"] = i.price_gross
        items.append(it)
    return dict(company=company_id, kind="vat", prices_gross=True, payment_method="card",
                sale_date=a.start_at.date().isoformat(), buyer={"contractor_id": a.contractor_id}, items=items, due_days=0,
                internal_notes=f"Wizyta {a.start_at:%d.%m.%Y %H:%M}")


# ---------------------------------------------------------------- wolne terminy i tydzien (wlasciciel 4.12.2026)

FREE_STEP = 30  # co ile minut proponujemy godziny (plus godzina tuz po kazdej wizycie)


def _busy(rows: list[Appointment], staff_id: int | None = None, room_id: int | None = None):
    return [(a.start_at, a.end_at) for a in rows if a.status in ACTIVE
            and ((staff_id and a.staff_id == staff_id) or (room_id and a.room_id == room_id))]


def free_slots(db: Session, company_id: int, people: list[Resource], room: Resource | None, minutes: int,
               start: dt.date, days: int = 7, now: dt.datetime | None = None) -> list[dict]:
    """Wolne godziny dla recepcji: dla kazdego dnia i kazdej osoby godziny startu, w ktorych wizyta o dlugosci
    `minutes` miesci sie w godzinach pracy i nie zderza sie z wizytami tej osoby (ani gabinetu, gdy wybrany).
    Proponujemy pelne i polowki godzin oraz godzine konca kazdej wizyty (zeby nie bylo dziur w grafiku)."""
    now = now or now_local()
    rows = in_range(db, company_id, start, start + dt.timedelta(days=days))
    absent = absences(db, company_id, start, start + dt.timedelta(days=days))
    length = dt.timedelta(minutes=minutes)
    out = []
    for i in range(days):
        day = start + dt.timedelta(days=i)
        per = []
        for p in people:
            busy = _busy(rows, p.id) + (_busy(rows, None, room.id) if room else [])
            times = []
            for h in available(p, day, absent):  # kazdy zakres osobno: wizyta nie wchodzi w przerwe ani urlop
                w0, w1 = dt.datetime.combine(day, h[0]), dt.datetime.combine(day, h[1])
                cand = set()
                t = w0
                while t < w1:
                    cand.add(t)
                    t += dt.timedelta(minutes=FREE_STEP)
                cand.update(e for _, e in busy if w0 <= e < w1)
                times += [t for t in sorted(cand) if t >= now and t + length <= w1
                          and not any(s < t + length and e > t for s, e in busy)]
            if times:
                per.append(dict(r=p, times=[t.time() for t in times]))
        out.append(dict(day=day, title=f"{DAYS_FULL[day.weekday()]} {day:%d.%m}", rows=per))
    return out


def _lanes(items: list[dict]) -> None:
    """Wizyty nachodzace na siebie w jednej kolumnie (rozne osoby w tym samym czasie) ida obok siebie."""
    items.sort(key=lambda x: (x["a"].start_at, x["a"].end_at))
    group: list[dict] = []
    lanes: list[dt.datetime] = []
    group_end = None

    def close():
        for x in group:
            x["n"] = len(lanes)
    for x in items:
        a = x["a"]
        if group_end is not None and a.start_at >= group_end:
            close()
            group, lanes, group_end = [], [], None
        lane = next((i for i, e in enumerate(lanes) if e <= a.start_at), None)
        if lane is None:
            lanes.append(a.end_at)
            lane = len(lanes) - 1
        else:
            lanes[lane] = a.end_at
        x["lane"] = lane
        group.append(x)
        group_end = a.end_at if group_end is None else max(group_end, a.end_at)
    close()
    for x in items:
        x["left"] = round(100 * x["lane"] / x["n"], 3)
        x["width"] = round(100 / x["n"], 3)


def week_view(db: Session, company_id: int, day: dt.date, staff: Resource | None = None) -> dict:
    """Tydzien (pon-nd) w kolumnach; wszystkie osoby (kolory osob) albo jedna wybrana osoba."""
    mon = day - dt.timedelta(days=day.weekday())
    people = [staff] if staff else resources(db, company_id, "person")
    rows = [a for a in in_range(db, company_id, mon, mon + dt.timedelta(days=7))
            if staff is None or a.staff_id == staff.id]
    days = [mon + dt.timedelta(days=i) for i in range(7)]
    absent = absences(db, company_id, mon, mon + dt.timedelta(days=6))
    start_h, end_h = 8, 18
    for d in days:
        for p in people:
            h = day_hours(p, d)
            if h:
                start_h, end_h = min(start_h, h[0].hour), max(end_h, h[1].hour + (1 if h[1].minute else 0))
    for a in rows:
        start_h = min(start_h, a.start_at.hour)
        end_h = max(end_h, 24 if a.end_at.date() != a.start_at.date() else a.end_at.hour + (1 if a.end_at.minute else 0))
    end_h = min(end_h, 24)
    total = (end_h - start_h) * 60
    slots = []
    for i in range(total // SLOT):
        t = (dt.datetime.combine(mon, dt.time(start_h)) + dt.timedelta(minutes=i * SLOT)).time()
        slots.append(dict(t=t, label=t.strftime("%H:%M") if t.minute == 0 else "", full=t.minute == 0))
    cols = []
    today = today_local()
    for d in days:
        t0 = dt.datetime.combine(d, dt.time(start_h))
        t1 = t0 + dt.timedelta(minutes=total)
        items = []
        for a in rows:
            s, e = max(a.start_at, t0), min(a.end_at, t1)
            if e <= s:
                continue
            items.append(dict(a=a, top=round((s - t0).total_seconds() / 60 / SLOT * SLOT_PX),
                              height=round(max(SLOT_PX, (e - s).total_seconds() / 60 / SLOT * SLOT_PX - 2))))
        _lanes(items)
        hours = [h for p in people for h in available(p, d, absent)]
        off = [(p, x) for p in people if (x := absence_on(absent, p.id, d))]
        bands = []
        if staff is not None:  # grafik jednej osoby: przerwy i urlop widac na siatce
            if off:
                bands = [dict(top=0, height=len(slots) * SLOT_PX, label=off[0][1].kind_label)]
            else:
                for a, b in breaks_of(day_ranges(staff, d)):
                    top = (dt.datetime.combine(d, a) - t0).total_seconds() / 60 / SLOT * SLOT_PX
                    hgt = (dt.datetime.combine(d, b) - dt.datetime.combine(d, a)).total_seconds() / 60 / SLOT * SLOT_PX
                    bands.append(dict(top=max(0, round(top)), height=round(hgt), label="przerwa"))
        cols.append(dict(day=d, title=f"{DAYS[d.weekday()]} {d:%d.%m}", today=d == today, items=items,
                         count=sum(1 for x in items if x["a"].status != "cancelled"), bands=bands,
                         off=[f"{p.name}: {x.kind_label}" for p, x in off],
                         work=[any(h[0] <= s["t"] < h[1] for h in hours) for s in slots]))
    sun = mon + dt.timedelta(days=6)
    return dict(day=day, mon=mon, prev=mon - dt.timedelta(days=7), next=mon + dt.timedelta(days=7), cols=cols,
                start=f"{start_h:02d}:00", slot_min=SLOT,
                slots=slots, height=len(slots) * SLOT_PX, slot_px=SLOT_PX, staff=staff,
                title=f"Tydzień {mon:%d.%m} – {sun:%d.%m.%Y}",
                count=sum(1 for a in rows if a.status != "cancelled" and mon <= a.start_at.date() <= sun),
                total=sum((a.total_gross for a in rows if a.status in ("done", "confirmed", "planned")
                           and mon <= a.start_at.date() <= sun), Decimal("0")))


def client_stats(db: Session, company_id: int, contractor_id: int, skip_id: int | None = None) -> dict:
    """Dla recepcji (wlasciciel 4.12.2026): ile wizyt klientka miala, ile odwolala, ile razy nie przyszla."""
    cond = [Appointment.company_id == company_id, Appointment.contractor_id == contractor_id]
    if skip_id:
        cond.append(Appointment.id != skip_id)
    out = {k: 0 for k in APPOINTMENT_STATUSES}
    for st in db.scalars(select(Appointment.status).where(*cond)):
        out[st] = out.get(st, 0) + 1
    out["upcoming"] = out["planned"] + out["confirmed"]
    return out
