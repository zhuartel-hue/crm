"""Uzupelnienie danych z Firmao, ktorych pierwszy import nie przeniosl (wlasciciel 2026-12-02):

1. Nazwa skrocona kontrahenta: w Firmao "label" (np. "Gryf Agencja Ochrony"), a "name" to pelna nazwa.
2. Odbiorca na fakturze: faktury z Firmao z innym odbiorca niz nabywca (np. nabywca POWIAT CHOJNICKI,
   odbiorca szkola). Rola: JST – odbiorca, gdy nabywca to gmina, powiat, miasto albo wojewodztwo; inaczej
   "odbiorca" (oddzial nabywcy). Faktury sa juz w KSeF (wyslalo je Firmao), tu uzupelniamy tylko dane w Sygnavo.
3. Jednostki, ktore w Sygnavo nie maja zadnej faktury jako nabywca, a w Firmao zawsze mialy tego samego nabywce,
   dostaja na karcie "nabywca na fakturach" (nowa faktura sama wpisze powiat jako nabywce, szkole jako odbiorce).

Wejscie: plik JSON (albo .json.gz) w ksztalcie paczki z tools/firmao_bundle.py: {"customers": [...],
"transactions": [...]}; wystarcza pola id/name/label/nipNumber i id/mode/customer/customerName/recipient/
recipientName/recipientNipNumber/recipientAddress. Rusza tylko rekordy z source_ref "firmao:<id>" wskazanej firmy,
nie nadpisuje nazwy skroconej ani odbiorcy wpisanych juz recznie. Ponowne uruchomienie niczego nie dubluje.

Mozna podac kilka plikow (np. paczke z eksportu i osobny plik z fakturami z odbiorca); rekordy sa laczone po id.

    python -m app.firmao_uzupelnij /tmp/b.json.gz /tmp/odbiorcy.json --firma 5551859956            # tylko liczby
    python -m app.firmao_uzupelnij /tmp/b.json.gz /tmp/odbiorcy.json --firma 5551859956 --zapisz   # zapisuje
"""
from __future__ import annotations

import argparse
import re
import sys
from collections import Counter

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import recipient
from .firmao_import import _country
from .models import Company, Contractor, Invoice

JST_WORDS = ("GMINA", "POWIAT", "MIASTO", "WOJEWÓDZTWO", "WOJEWODZTWO", "STAROSTWO")


def _id(v) -> int | None:
    if isinstance(v, dict):
        v = v.get("id")
    try:
        return int(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _addr(a: dict | None) -> tuple[str, str]:
    """(tekst "ulica\\nkod miasto", kod kraju) z adresu Firmao."""
    a = a or {}
    street = str(a.get("street") or "").strip()
    city = " ".join(x for x in (str(a.get("postCode") or "").strip(), str(a.get("city") or "").strip()) if x)
    country = _country(a.get("country"))  # Firmao podaje nazwe kraju ("Polska")
    return "\n".join(x for x in (street, city) if x), country


def _norm(s: str | None) -> str:
    return re.sub(r"\s+", " ", (s or "").strip()).upper()


def _key(s: str | None) -> str:
    """Nazwa do porownan: same litery i cyfry, wielkie (spacje, cudzyslowy, kropki bez znaczenia)."""
    return re.sub(r"[\W_]+", "", (s or "").upper())


def _nip(v) -> str:
    return re.sub(r"[^0-9A-Za-z]", "", str(v or ""))


def _truncated(label: str, name: str) -> bool:
    """Etykieta z Firmao, ktora jest tylko ucietym poczatkiem pelnej nazwy (np. "AJA-ALKON  SPÓŁKA")."""
    return _key(name).startswith(_key(label))


def _nip_book(db: Session, company: Company, data: dict) -> tuple[dict[str, str], dict[str, dict[str, int]]]:
    """Nazwa jednostki (klucz _key) -> NIP z 10 cyfr, z faktur i klientow Firmao oraz kontrahentow i odbiorcow w Sygnavo.

    Kazdy dokument liczy sie raz: kontrahent "firmao:X" to ten sam klient X z Firmao, a faktura "firmao:Y" to ta sama
    transakcja Y (takze gdy NIP wpisalo tam wczesniejsze uruchomienie), wiec ponowne uruchomienie nic nie zmienia.
    NIP podajemy tylko, gdy wszystkie zrodla zgadzaja sie co do jednego. Rozne NIP-y = konflikt do decyzji czlowieka
    (nazwa -> {NIP: liczba dokumentow}); nigdy nie wybieramy przez glosowanie."""
    seen: dict[str, dict[str, set]] = {}

    def add(doc, name, nip):
        k, n = _key(name), _nip(nip)
        if k and re.fullmatch(r"\d{10}", n):
            seen.setdefault(k, {}).setdefault(n, set()).add(doc)

    def ref(source_ref, kind, own_id):
        m = re.fullmatch(r"firmao:(\d+)", source_ref or "")
        return (kind, int(m.group(1))) if m else (kind + "-sygnavo", own_id)

    for r in data.get("customers") or []:
        add(("klient", _id(r)), r.get("name"), r.get("nipNumber"))
        add(("klient", _id(r)), r.get("label"), r.get("nipNumber"))
    for t in data.get("transactions") or []:
        add(("faktura", _id(t)), t.get("recipientName"), t.get("recipientNipNumber"))
        add(("faktura", _id(t)), (t.get("recipient") or {}).get("label"), t.get("recipientNipNumber"))
    for c in db.scalars(select(Contractor).where(Contractor.company_id == company.id)):
        add(ref(c.source_ref, "klient", c.id), c.name, c.nip)
        add(ref(c.source_ref, "klient", c.id), c.short_name, c.nip)
    for iid, sref, name, nip in db.execute(select(Invoice.id, Invoice.source_ref, Invoice.recipient_name,
                                                  Invoice.recipient_nip).where(Invoice.company_id == company.id,
                                                                               Invoice.recipient_nip != "")):
        add(ref(sref, "faktura", iid), name, nip)
    book, conflicts = {}, {}
    for k, by_nip in seen.items():
        if len(by_nip) == 1:
            book[k] = next(iter(by_nip))
        else:
            conflicts[k] = {n: len(docs) for n, docs in sorted(by_nip.items())}
    return book, conflicts


def run(db: Session, company: Company, data: dict, nip_decisions: dict[str, str] | None = None) -> dict:
    """nip_decisions: {nazwa jednostki: NIP} rozstrzygniete przez czlowieka (konflikt_nip albo bez_nip); wygrywa nad zrodlami."""
    out = {"skrocone": 0, "skrocone_uciete_usuniete": 0, "odbiorcy": 0, "nip_odbiorcy_uzupelniony": 0,
           "odbiorcy_bez_faktury_w_sygnavo": 0, "nabywca_na_karcie": 0, "pominiete_reczne": 0, "jednostki": [],
           "konflikt_nip": [], "bez_nip": []}
    mine = {c.source_ref: c for c in db.scalars(select(Contractor).where(
        Contractor.company_id == company.id, Contractor.source_ref.like("firmao:%")))}

    # 1. Nazwy skrocone
    for r in data.get("customers") or []:
        c = mine.get(f"firmao:{_id(r)}")
        label, name = (r.get("label") or "").strip(), (r.get("name") or "").strip()
        if c is None or not label:
            continue
        if _truncated(label, name) or _truncated(label, c.name):
            # Ucieta pelna nazwa to nie nazwa skrocona; jesli wpisalo ja wczesniejsze uruchomienie, usuwamy.
            if c.short_name and c.short_name == label[:120]:
                c.short_name = ""
                out["skrocone_uciete_usuniete"] += 1
            continue
        if _norm(label) == _norm(name) or _norm(label) == _norm(c.name):
            continue
        if c.short_name:
            if c.short_name != label[:120]:
                out["pominiete_reczne"] += 1
            continue
        c.short_name = label[:120]
        out["skrocone"] += 1

    # 2. Odbiorcy na fakturach sprzedazy
    invs = {i.source_ref: i for i in db.scalars(select(Invoice).where(
        Invoice.company_id == company.id, Invoice.source_ref.like("firmao:%")))}
    units: dict[int, set[int]] = {}
    book, conflicts = _nip_book(db, company, data)
    for name, nip in (nip_decisions or {}).items():
        if not re.fullmatch(r"\d{10}", _nip(nip)):
            raise ValueError(f"NIP dla „{name}” musi mieć 10 cyfr.")
        book[_key(name)] = _nip(nip)
        conflicts.pop(_key(name), None)
    clash: dict[str, str] = {}  # nazwa -> opis konfliktu (tylko dla odbiorcow, ktorym brakuje NIP)

    def lookup(name: str) -> str:
        k = _key(name)
        if k in conflicts:
            clash.setdefault(k, f"{name}: " + ", ".join(f"{n} ({c} dok.)" for n, c in conflicts[k].items()))
        return book.get(k, "")
    for t in data.get("transactions") or []:
        if str(t.get("mode") or "SALE").upper() != "SALE":
            continue
        rname = (t.get("recipientName") or (t.get("recipient") or {}).get("label") or "").strip()
        buyer_name = (t.get("customerName") or (t.get("customer") or {}).get("label") or "").strip()
        rid, bid = _id(t.get("recipient")), _id(t.get("customer"))
        if not rname or (rid and rid == bid) or _norm(rname) == _norm(buyer_name):
            continue
        inv = invs.get(f"firmao:{_id(t)}")
        if inv is None:
            out["odbiorcy_bez_faktury_w_sygnavo"] += 1
            continue
        unit = mine.get(f"firmao:{rid}") if rid else None
        if recipient.has(inv):
            if _norm(inv.recipient_name) != _norm(rname):
                out["pominiete_reczne"] += 1
            elif not inv.recipient_nip and lookup(rname):
                inv.recipient_nip = lookup(rname)  # odbiorca z wczesniejszego uruchomienia bez NIP
                out["nip_odbiorcy_uzupelniony"] += 1
            continue
        address, country = _addr(t.get("recipientAddress"))
        jst = any(w in _norm(inv.buyer_name or buyer_name) for w in JST_WORDS)
        inv.recipient_contractor_id = unit.id if unit is not None else None
        inv.recipient_name = rname[:300]
        nip = _nip(t.get("recipientNipNumber")) or _nip(unit.nip if unit else "")
        if not nip and lookup(rname):
            nip = lookup(rname)  # ta sama jednostka ma jeden NIP na innych fakturach albo karcie
            out["nip_odbiorcy_uzupelniony"] += 1
        inv.recipient_nip = nip[:20]
        inv.recipient_address = address or ("\n".join(unit.address_lines) if unit else "")
        inv.recipient_country = country
        inv.recipient_role = "8" if jst else "2"
        out["odbiorcy"] += 1
        if unit is not None and inv.contractor_id:
            units.setdefault(unit.id, set()).add(inv.contractor_id)

    for i in invs.values():
        if recipient.problem(i):
            lookup(i.recipient_name)
            out["bez_nip"].append(f"{i.number}: {i.recipient_name}")
    out["konflikt_nip"] = sorted(clash.values())

    # 3. "Nabywca na fakturach" dla jednostek bez wlasnych faktur jako nabywca, z jednym nabywca w historii
    for unit_id, buyers in units.items():
        unit = db.get(Contractor, unit_id)
        if unit is None or unit.invoice_buyer_id or len(buyers) != 1:
            continue
        own = db.scalar(select(func.count(Invoice.id)).where(Invoice.contractor_id == unit_id)) or 0
        if own:
            continue
        payer = db.get(Contractor, next(iter(buyers)))
        if payer is None or payer.company_id != unit.company_id or payer.id == unit.id:
            continue
        unit.invoice_buyer_id = payer.id
        unit.invoice_role = "8" if any(w in _norm(payer.name) for w in JST_WORDS) else "2"
        out["nabywca_na_karcie"] += 1
        out["jednostki"].append(f"{unit.name} → {payer.name}")
    return out


def merge(parts: list[dict]) -> dict:
    """Laczy paczki: ten sam rekord (po id) z kilku plikow skleja pola, pozniejszy plik wygrywa."""
    out: dict[str, dict] = {"customers": {}, "transactions": {}}
    for part in parts:
        for key in out:
            for r in part.get(key) or []:
                k = _id(r)
                if k is not None:
                    out[key][k] = {**out[key].get(k, {}), **{a: b for a, b in r.items() if b not in (None, "")}}
    return {key: list(v.values()) for key, v in out.items()}


def main(argv=None) -> int:
    from .db import SessionLocal
    from .firmao_cli import read_bundle

    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("plik", nargs="+")
    ap.add_argument("--firma", required=True, help="NIP albo krótka nazwa firmy w Sygnavo")
    ap.add_argument("--zapisz", action="store_true", help="bez tego tylko liczby, nic nie zostaje w bazie")
    ap.add_argument("--nip", action="append", default=[], metavar="NAZWA=NIP",
                    help="NIP jednostki wybrany przez czlowieka (konflikt_nip / bez_nip); mozna podac kilka razy")
    a = ap.parse_args(argv)
    data = merge([read_bundle(p) for p in a.plik])
    with SessionLocal() as db:
        company = db.scalar(select(Company).where((Company.nip == a.firma) | (Company.short_name == a.firma)))
        if company is None:
            print(f"Nie ma firmy {a.firma}", file=sys.stderr)
            return 2
        decisions = dict(x.rsplit("=", 1) for x in a.nip if "=" in x)
        out = run(db, company, data, decisions)
        for k, v in out.items():
            if k not in ("jednostki", "bez_nip", "konflikt_nip"):
                print(f"{k}: {v}")
        for line in out["jednostki"]:
            print(f"  nabywca na karcie: {line}")
        print(f"konflikt_nip (rozne NIP-y tej samej jednostki, decyduje czlowiek): {len(out['konflikt_nip'])}")
        for line in out["konflikt_nip"]:
            print(f"  {line}")
        print(f"bez_nip (JST/GV bez NIP, do uzupelnienia recznie): {len(out['bez_nip'])}")
        for line in out["bez_nip"]:
            print(f"  {line}")
        if a.zapisz:
            db.commit()
            print("ZAPISANO")
        else:
            db.rollback()
            print("Próba: nic nie zapisano (dodaj --zapisz).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
