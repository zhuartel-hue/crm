"""Przelaczniki funkcji per organizacja (feature flags).

Wszyscy klienci korzystaja z tego samego programu, ale nowa funkcja moze najpierw dzialac tylko w
wybranych organizacjach (np. Margot i ARI), a dopiero po sprawdzeniu u wszystkich. Ustawienia firmy
(logo, numeracja, szablony, statusy) zawsze byly i sa osobne dla kazdej firmy.

Etapy funkcji:
- "beta": wlaczona tylko organizacjom, ktore maja jej klucz w Organisation.features,
- "all": wlaczona wszystkim (klucz w Organisation.features nie ma juz znaczenia),
- "off": wylaczona wszystkim (np. awaryjnie).
Nowa funkcja: dopisz ja do FEATURES ze stage="beta", w kodzie/szablonie sprawdzaj enabled()/feature(),
po sprawdzeniu zmien stage na "all", a gdy jest u wszystkich - usun przelacznik z kodu.

Moduly (MODULES) to czesci programu sprzedawane w planach (Start, Faktury, Firma, Handel, Biznes).
Modul ma sciezki stron (paths): gdy jest wylaczony, znika z menu i jego strony sa zablokowane.
Domyslnie organizacja ma moduly swojego planu (PLANS); wlasciciel Sygnavo moze w Panelu Sygnavo
(/operator) recznie wlaczyc modul spoza planu (dodatek, modul na zamowienie klienta) albo wylaczyc
modul z planu. Reczne ustawienia sa w Organisation.features: "klucz" = wlaczony, "-klucz" = wylaczony.
Plan "wewnetrzny" (Margot, ARI) ma wszystkie moduly.
"""
from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.orm import Session

from .models import Organisation


@dataclass(frozen=True)
class Feature:
    label: str
    stage: str  # beta / all / off
    paths: tuple[str, ...] = ()  # strony modulu (prefiksy); puste = zwykla funkcja, nie modul
    plan: str = ""  # najnizszy plan z tym modulem; "" = tylko recznie (dodatek)
    # Modul branzowy (np. Wizyty dla salonow): plan wewnetrzny nie dostaje go sam, trzeba go wlaczyc recznie
    # w Panelu Sygnavo albo dopisac do planu. Dzieki temu Margot i ARI nie widza nowych modulow branzowych.
    optin: bool = False


FEATURES: dict[str, Feature] = {
    # Przyklad i test mechanizmu; prawdziwe funkcje dopisujemy tu przy ich budowie.
    "dwuetapowe_wymuszone": Feature("Wymuszona weryfikacja dwuetapowa dla właściciela i księgowości", "beta"),
    "asystent_ai": Feature("Asystent AI (okienko Pomoc ze zrzutami ekranu)", "beta"),
    "czytnik_kodow": Feature("Czytnik kodów kreskowych na fakturze, WZ, zamówieniu i ofercie", "beta"),
    "powiadomienia": Feature("Powiadomienia push na telefon i komputer", "all"),
}


# Plany od najmniejszego. Cena za uzytkownika miesiecznie (cennik v5, netto, docs/wiedza i raport cennika).
PLANS: dict[str, tuple[str, str]] = {
    "start": ("Start", "0 zł"),
    "faktury": ("Faktury", "24 zł"),
    "firma": ("Firma", "89 zł"),
    "handel": ("Handel", "139 zł"),
    "biznes": ("Biznes", "199 zł"),
    "wewnetrzny": ("Wewnętrzny (wszystko)", "bez opłat"),
}
_PLAN_ORDER = list(PLANS)

# Miejsce na dane (GB na uzytkownika, sumowane w pule organizacji) i limit faktur w miesiacu (0 = bez limitu).
# Decyzja wlasciciela 30.11.2026: wariant B; Start po okresie probnym 5 faktur/mies. z KSeF, reszta tylko odczyt.
PLAN_GB: dict[str, int] = {"start": 1, "faktury": 5, "firma": 10, "handel": 20, "biznes": 50}
PLAN_INVOICES: dict[str, int] = {"start": 5}

# Moduly sprzedawane w planach (zgodnie z cennikiem na sygnavo.com, strona/src/_plany.html). Plan "" = dodatek
# wlaczany recznie (Bank 5 zl/konto, API 49 zl w Firma/Handel, Auta).
# Moduly sprzedawane w planach. Faktury, kontrahenci, produkty, Start, ustawienia i konto sa zawsze.
MODULES: dict[str, Feature] = {
    "naleznosci": Feature("Należności i przypomnienia", "all", ("/naleznosci",), "faktury"),
    "platnosci_online": Feature("Płatności online (BLIK, szybki przelew, karta) z linkiem w mailu", "all",
                                ("/ustawienia/platnosci",), "faktury"),
    "umowy": Feature("Umowy i faktury cykliczne", "all", ("/umowy", "/cykliczne"), "firma"),
    "koszty": Feature("Koszty z KSeF", "all", ("/koszty",), "start"),
    "poczta": Feature("Poczta i szablony maili", "all", ("/poczta", "/szablony"), "faktury"),
    "poprawki_ai": Feature("Poprawianie tekstu maili przez AI (przycisk „Popraw tekst”)", "all", (), "faktury"),
    "koszty_ai": Feature("Koszt ze zdjęcia faktury lub paragonu (odczyt AI, płatny dodatek)", "all", (), ""),
    "raporty": Feature("Raporty sprzedaży i kosztów", "all", ("/raporty",), "faktury"),
    "oferty": Feature("Oferty", "all", ("/oferty",), "firma"),
    "magazyn": Feature("Magazyn WZ / PZ", "all", ("/wz",), "firma"),
    "kontakty": Feature("Osoby kontaktowe", "all", ("/kontakty",), "firma"),
    "zadania": Feature("Zadania", "all", ("/zadania",), "firma"),
    "kalendarz": Feature("Kalendarz", "all", ("/kalendarz",), "firma"),
    "sprzet": Feature("Sprzęt i serwis", "all", ("/sprzet",), "firma"),
    "polaczenia": Feature("Połączenia telefoniczne", "all", ("/polaczenia",), "firma"),
    "zamowienia": Feature("Zamówienia", "all", ("/zamowienia",), "firma"),
    "integracje": Feature("Integracje (sklep, Allegro, kurierzy)", "all", ("/ustawienia/integracje",), "handel"),
    # INTEGRACJA SMS (wlasciciel 4.12.2026 21:32): SMS-y z konta Sygnavo, klient placi za wyslane SMS-y;
    # modul od planu Firma (decyzja wlasciciela).
    "sms": Feature("SMS do klientów i przypomnienia o wizytach (płatne za wysłany SMS)", "all", ("/ustawienia/sms",),
                   "firma"),
    "bank": Feature("Bank (operacje i dopasowanie wpłat)", "all", ("/bank",), ""),
    "api": Feature("API i połączenie z Claude", "all", ("/dostep",), "biznes"),
    "auta": Feature("Auta (komis)", "all", ("/auta",), ""),
    # Wlasciciel 2026-12-05 ("6 oba"): w cenie od planu Firma, w nizszych planach platny dodatek DOCS_ADDON_PRICE
    # zl netto miesiecznie za firme (NIP), kupowany przez klienta w Ustawienia -> Plan i platnosc (app/plan_change.py).
    "dokumenty": Feature("Dokumenty (foldery i pliki firmy)", "all", ("/dokumenty",), "firma"),
    # Wlasciciel 5.12.2026 (wariant B): 49 zl za pierwszego specjaliste, 29 zl za kolejnych, max 299 zl za firme.
    "wizyty": Feature("Recepcja: wizyty i grafik (49 zł + 29 zł za kolejnego specjalistę, max 299 zł)", "all", ("/wizyty", "/ustawienia/grafik"), "", optin=True),
    # Wlasciciel 2026-12-04: platny dodatek 9 zl netto miesiecznie za pracownika w kartotece (app/pracownicy.py).
    # Wlaczany recznie (Panel Sygnavo), takze w planie wewnetrznym: Margot i ARI nie dostaja go same.
    "pracownicy": Feature("Pracownicy (kartoteka, urlopy, czas pracy; 9 zł za pracownika)", "all",
                          ("/pracownicy", "/moj"), "", optin=True),
    # Wlasciciel 2026-12-05: wynajem apartamentow na doby i sprzatanie; platny dodatek 99 zl za pierwszy apartament
    # + 39 zl za kazdy kolejny miesiecznie (app/apartamenty.py). Wlaczany recznie, takze w planie wewnetrznym.
    "apartamenty": Feature("Apartamenty: rezerwacje i sprzątanie (99 zł + 39 zł za kolejny apartament)", "all",
                           ("/apartamenty", "/sprzatanie"), "", optin=True),
}


DOCS_ADDON_PRICE = 19  # zl netto miesiecznie za firme, modul Dokumenty jako dodatek w planach Start i Faktury


def get(key: str) -> Feature | None:
    return FEATURES.get(key) or MODULES.get(key)


def all_keys() -> list[str]:
    return [*FEATURES, *MODULES]


# --- plany zapisane w bazie (edytor w Panelu Sygnavo) -----------------------------------------------
# PLANS i Feature.plan to tylko stan poczatkowy. Wlasciciel Sygnavo zmienia sklad, nazwy i ceny planow
# oraz dodaje nowe plany w /operator; zapis w app_settings pod kluczem PLANS_KEY (JSON).
PLANS_KEY = "plany"
# Platnosc roczna: 12 miesiecy z rabatem (wlasciciel 2026-12-03: przelacznik miesiac/rok, przy roku -10%;
# wczesniej rok = 10 miesiecy, "2 miesiace gratis").
YEAR_DISCOUNT_PCT = 10


def year_price(month) -> "Decimal":
    """Cena za rok z miesiecznej: 12 miesiecy minus YEAR_DISCOUNT_PCT, do grosza (np. 89 -> 961.20)."""
    from decimal import ROUND_HALF_UP, Decimal

    return (Decimal(str(month)) * 12 * (100 - YEAR_DISCOUNT_PCT) / 100).quantize(Decimal("0.01"), ROUND_HALF_UP)


INTERNAL = "wewnetrzny"  # zawsze wszystkie moduly, nieedytowalny


def default_plans() -> list[dict]:
    out = []
    for key, (name, price) in PLANS.items():
        if key == INTERNAL:
            continue
        idx = _PLAN_ORDER.index(key)
        mods = [k for k, f in MODULES.items() if f.plan and _PLAN_ORDER.index(f.plan) <= idx]
        out.append({"key": key, "name": name, "price": price, "modules": mods,
                    "gb": PLAN_GB.get(key, 0), "invoices": PLAN_INVOICES.get(key, 0)})
    return out


def _int(v, default: int) -> int:
    try:
        return max(0, int(v))
    except (TypeError, ValueError):
        return default


# Moduly, ktore istnialy, zanim zapis planow zaczal pamietac liste znanych modulow ("known"). Modul dodany pozniej
# (np. Dokumenty, 5.12.2026) trafia sam do zapisanych planow od swojego Feature.plan; usuniety recznie z planu
# w Panelu Sygnavo juz nie wraca, bo po zapisie jest na liscie "known".
_LEGACY_KNOWN = frozenset(MODULES) - {"dokumenty"}


def _new_modules(p: dict) -> list[str]:
    key = str(p.get("key"))
    if key not in _PLAN_ORDER:
        return []
    known = set(p["known"]) if isinstance(p.get("known"), list) else _LEGACY_KNOWN
    have = set(p.get("modules", []))
    idx = _PLAN_ORDER.index(key)
    return [k for k, f in MODULES.items() if k not in known and k not in have and f.plan
            and f.plan in _PLAN_ORDER and _PLAN_ORDER.index(f.plan) <= idx]


def load_plans(db: Session | None) -> list[dict]:
    """Plany do sprzedazy (bez wewnetrznego), w kolejnosci. Odczyt raz na sesje bazy."""
    import json

    if db is None:
        return default_plans()
    cached = db.info.get(PLANS_KEY)
    if cached is not None:
        return cached
    from .models import AppSetting

    plans = default_plans()
    row = db.get(AppSetting, PLANS_KEY)
    if row is not None and row.value:
        try:
            data = json.loads(row.value)
            plans = [{"key": str(p["key"]), "name": str(p["name"]), "price": str(p.get("price", "")),
                      "modules": [m for m in p.get("modules", []) if m in MODULES] + _new_modules(p),
                      "gb": _int(p.get("gb"), PLAN_GB.get(str(p["key"]), 0)),
                      "invoices": _int(p.get("invoices"), PLAN_INVOICES.get(str(p["key"]), 0))}
                     for p in data if p.get("key") and p["key"] != INTERNAL]
        except (ValueError, TypeError, KeyError):
            pass
    db.info[PLANS_KEY] = plans
    return plans


def save_plans(db: Session, plans: list[dict]) -> None:
    import json

    from .models import AppSetting

    row = db.get(AppSetting, PLANS_KEY)
    if row is None:
        row = AppSetting(key=PLANS_KEY, value="")
        db.add(row)
    row.value = json.dumps([{**p, "known": sorted(MODULES)} for p in plans], ensure_ascii=False)
    db.info[PLANS_KEY] = plans


def plan_names(db: Session | None) -> dict[str, tuple[str, str]]:
    """{klucz: (nazwa, cena)} wszystkich planow, z wewnetrznym na koncu."""
    out = {p["key"]: (p["name"], p["price"]) for p in load_plans(db)}
    out[INTERNAL] = PLANS[INTERNAL]
    return out


def plan_info(db: Session | None, plan: str | None) -> dict | None:
    """Caly wpis planu (moduly, GB na osobe, limit faktur); None dla wewnetrznego albo nieznanego."""
    for p in load_plans(db):
        if p["key"] == plan:
            return p
    return None


def plan_modules(db: Session | None, plan: str | None) -> set[str] | None:
    """Moduly planu; None = wszystkie (plan wewnetrzny albo nieznany, jak dotad)."""
    if plan == INTERNAL:
        return None
    for p in load_plans(db):
        if p["key"] == plan:
            return set(p["modules"])
    return None


def _db_of(org: Organisation | None) -> Session | None:
    from sqlalchemy.orm import object_session

    return object_session(org) if org is not None else None


def plan_has(plan: str | None, key: str, db: Session | None = None) -> bool:
    """Czy modul jest w planie."""
    if key not in MODULES:
        return False
    mods = plan_modules(db, plan)
    if mods is None:  # plan wewnetrzny: wszystkie moduly poza branzowymi (optin)
        return not MODULES[key].optin
    return key in mods


def org_keys(org: Organisation | None) -> set[str]:
    return {k.strip() for k in (org.features or "").split(",") if k.strip()} if org else set()


def enabled(org: Organisation | None, key: str) -> bool:
    f = get(key)
    if f is None or f.stage == "off":
        return False
    keys = org_keys(org)
    if "-" + key in keys:
        return False
    if key in keys:
        return True
    if key in MODULES:
        if org is None:
            return not f.optin
        return plan_has(effective_plan(org), key, _db_of(org))
    return f.stage == "all"


def in_trial(org: Organisation | None) -> bool:
    import datetime as dt

    if org is None or org.trial_ends_at is None:
        return False
    return org.trial_ends_at > dt.datetime.now(dt.UTC).replace(tzinfo=None)


def top_plan(db: Session | None) -> str:
    plans = load_plans(db)
    return plans[-1]["key"] if plans else "biznes"


def effective_plan(org: Organisation | None) -> str | None:
    """Plan, wedlug ktorego dzialaja moduly: w okresie probnym plan wybrany przy rejestracji, potem `plan`
    (po rejestracji "start", po oplaceniu wybrany)."""
    if org is None:
        return None
    if org.plan != INTERNAL and in_trial(org):
        keys = {p["key"] for p in load_plans(_db_of(org))}
        return org.chosen_plan if org.chosen_plan in keys else top_plan(_db_of(org))
    return org.plan


def source(org: Organisation | None, key: str) -> str:
    """Skad bierze sie stan: "plan" (domyslny) albo "recznie" (ustawione w Panelu Sygnavo)."""
    keys = org_keys(org)
    return "recznie" if key in keys or "-" + key in keys else "plan"


def set_enabled(db: Session, org: Organisation, key: str, on: bool | None) -> None:
    """on=True/False ustawia recznie, on=None przywraca domyslny stan z planu."""
    f = get(key)
    if f is None:
        raise ValueError(f"Nieznana funkcja: {key}")
    keys = org_keys(org) - {key, "-" + key}
    if on is True:
        keys.add(key)
    elif on is False and (key in MODULES or f.stage == "all"):
        keys.add("-" + key)
    org.features = ",".join(sorted(keys))


# Klient bez oplat (wlasciciel 5.12.2026: "dam kilku klientom za darmo aplikacje, bo bede ja testowal dzieki nim"):
# znacznik w Organisation.features ustawiany w Panelu Sygnavo. Firma ma swoj plan i dodatki, ale nic nie placi:
# nie kupuje planu ani dodatkow sama, nie dostaje przypomnien o koncu okresu probnego. Po odznaczeniu placi za plan.
FREE_KEY = "bez_oplat"


def free_of_charge(org: Organisation | None) -> bool:
    return FREE_KEY in org_keys(org)


def set_free_of_charge(org: Organisation, on: bool) -> None:
    keys = org_keys(org) - {FREE_KEY}
    if on:
        keys.add(FREE_KEY)
    org.features = ",".join(sorted(keys))


def trial_ended(org: Organisation | None) -> bool:
    return org is not None and org.trial_ends_at is not None and not in_trial(org)


def readonly_keys(org: Organisation | None) -> set[str]:
    """Moduly spoza planu po okresie probnym (decyzja wlasciciela 30.11.2026): dane zostaja i mozna je
    ogladac, ale nie mozna nic dodac ani zmienic. Moduly wylaczone recznie w Panelu Sygnavo sa zamkniete."""
    if not trial_ended(org) or org.plan == INTERNAL:
        return set()
    return {k for k, f in MODULES.items() if f.paths and f.stage != "off" and not enabled(org, k)
            and source(org, k) == "plan"}


def readonly_paths(org: Organisation | None) -> tuple[str, ...]:
    """Prefiksy stron modulow tylko do odczytu."""
    return tuple(p for k in sorted(readonly_keys(org)) for p in MODULES[k].paths)


def blocked_paths(org: Organisation | None) -> tuple[str, ...]:
    """Prefiksy stron wylaczonych modulow tej organizacji (bez modulow tylko do odczytu)."""
    ro = readonly_keys(org)
    return tuple(p for k, f in MODULES.items() if k not in ro and not enabled(org, k) for p in f.paths)


def _cli(argv: list[str]) -> int:
    """python -m app.features wlacz|wylacz <klucz> <id organizacji|wszystkie> - przelacznik funkcji."""
    from sqlalchemy import select

    from .db import SessionLocal

    if len(argv) != 3 or argv[0] not in ("wlacz", "wylacz") or argv[1] not in all_keys():
        print(_cli.__doc__)
        print("Klucze: " + ", ".join(all_keys()))
        return 2
    with SessionLocal() as db:
        q = select(Organisation)
        if argv[2] != "wszystkie":
            q = q.where(Organisation.id == int(argv[2]))
        for org in db.scalars(q).all():
            set_enabled(db, org, argv[1], argv[0] == "wlacz")
            print(f"{org.id} {org.name}: {argv[1]} {'włączony' if argv[0] == 'wlacz' else 'wyłączony'}")
        db.commit()
    return 0


if __name__ == "__main__":
    import sys

    raise SystemExit(_cli(sys.argv[1:]))
