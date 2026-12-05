"""Import wyciagow bankowych i dopasowanie wplat do faktur.

Zasady dopasowania (tylko wplywy, faktury wystawione z niezaplacona kwota):
1. Numer faktury w tytule przelewu (bez spacji, bez wielkosci liter) i kwota <= do zaplaty
   -> zaksiegowane automatycznie ("auto").
   Numer zapisany inaczej ("F-a:2026/09/07", "fakt.26/10/029", "10,11/09/2026", "2026/10/003,004") liczy sie
   tylko, gdy kwota sie zgadza albo nadawca jest nabywca faktury.
   Kilka numerow w tytule i kwota = suma -> przelew dzielony na wszystkie faktury (bank_allocations); faktury
   z tytulu juz zaplacone wliczaja sie do sumy (np. "2026/10/003,004", gdy 003 byla oznaczona wczesniej).
   Numer w tytule wskazuje fakture juz zaplacona -> nic nie proponujemy (nie szukamy innej faktury z ta kwota).
2. Dokladnie jedna faktura z kwota do zaplaty rowna wplacie i nazwa albo NIP nabywcy pasuje
   do nadawcy/tytulu -> zaksiegowane automatycznie.
3. Inaczej, jesli jest jedna faktura z ta sama kwota albo pasujacym nabywca -> propozycja
   ("suggested") do potwierdzenia jednym kliknieciem; nie, gdy nadawca to wyraznie inny nabywca.
Zaksiegowanie dodaje kwote do Invoice.paid; cofniecie ja odejmuje.
"""
from __future__ import annotations

import datetime as dt

import re
import unicodedata
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import clock
from .. import calc
from ..models import BankAllocation, BankTransaction, Company, Invoice
from .. import notify
from ..services import audit
from . import mt940

STATES = {
    "auto": "dopasowano automatycznie",
    "manual": "dopasowano ręcznie",
    "suggested": "propozycja",
    "none": "bez dopasowania",
    "ignored": "pominięto",
    "out": "wypływ",
    # Rozpoznane bez ksiegowania, poza lista "do sprawdzenia":
    "settled": "faktura już zapłacona",  # tytul wskazuje fakture oznaczona wczesniej jako zaplacona (np. import)
    "own": "własny przelew",  # z wlasnego rachunku firmy (np. rachunek VAT, drugie konto)
    "payout": "wypłata z platformy",  # Allegro, Przelewy24, PayU, Stripe/Shopify...
    "check": "do sprawdzenia",  # uzytkownik cofnal rozpoznanie: program juz tego nie rusza
}
REVIEW_STATES = ("suggested", "none")

# Nadawcy, ktorzy wyplacaja srodki ze sprzedazy (nie sa klientami z fakturami).
_PAYOUT = re.compile(r"\b(allegro\s*finance|allegro\s*pay|paypro|przelewy\s*24|payu|stripe|shopify|paypal|blue\s*media|"
                     r"autopay|tpay|krajowy\s*integrator\s*platnosci|dotpay|imoje|sumup|amazon\s*payments|"
                     r"ebay|vinted|erli)\b", re.I)

_STOP = {"sp", "z", "o", "oo", "s", "a", "sa", "spolka", "firma", "ul", "pl", "zoo", "spzoo", "the", "i"}


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return s


def _compact(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", _norm(s))


def _words(s: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]{3,}", _norm(s)) if w not in _STOP}


def company_for_account(db: Session, account: str) -> Company | None:
    digits = re.sub(r"\D", "", account)[-26:]
    if not digits:
        return None
    for c in db.scalars(select(Company)):
        if re.sub(r"\D", "", c.bank_account or "")[-26:] == digits:
            return c
    # Pozostale (niedomyslne) konta firm z Ustawien → Konta bankowe.
    from ..models import CompanyBankAccount
    for a in db.scalars(select(CompanyBankAccount).order_by(CompanyBankAccount.id)):
        if re.sub(r"\D", "", a.account or "")[-26:] == digits:
            return db.get(Company, a.company_id)
    return None


def open_invoices(db: Session, company_id: int) -> list[Invoice]:
    return list(db.scalars(
        select(Invoice).where(Invoice.company_id == company_id, Invoice.status == "issued",
                              Invoice.kind != "correction", Invoice.paid < Invoice.total_gross)
        .order_by(Invoice.issue_date)
    ))


def _number_in_title(inv: Invoice, title_c: str) -> bool:
    if not inv.number:
        return False
    num = _compact(inv.number)
    if len(num) < 4 or num not in title_c:
        return False
    # "FV/1/11/2026" nie moze pasowac do tytulu "FV/11/11/2026": sprawdz, czy przed numerem nie stoi cyfra.
    i = title_c.find(num)
    while i != -1:
        before = title_c[i - 1] if i > 0 else ""
        after = title_c[i + len(num)] if i + len(num) < len(title_c) else ""
        if not (before.isdigit() and num[0].isdigit()) and not (after.isdigit() and num[-1].isdigit()):
            return True
        i = title_c.find(num, i + 1)
    return False


def _buyer_match(inv: Invoice, tx: BankTransaction) -> bool:
    nip = re.sub(r"\D", "", inv.buyer_nip or "")
    hay = re.sub(r"\D", "", tx.title or "")
    if len(nip) == 10 and nip in hay:
        return True
    buyer = _words(inv.buyer_name)
    sender = _words(tx.counterparty) | _words(tx.title)
    if not buyer:
        return False
    common = buyer & sender
    return len(common) >= min(2, len(buyer))


# Numer faktury jako (rok, miesiac, kolejny): "2026/09/032" i "32/09/2026".
def invoice_key(number: str | None) -> tuple[int, int, int] | None:
    parts = re.findall(r"\d+", number or "")
    if len(parts) != 3:
        return None
    a, b, c = parts
    if len(a) == 4 and a.startswith("20"):
        y, m, n = int(a), int(b), int(c)
    elif len(c) == 4 and c.startswith("20"):
        y, m, n = int(c), int(b), int(a)
    else:
        return None
    return (y, m, n) if 1 <= m <= 12 and n > 0 else None


_NUMS = r"\d{1,4}(?:\s*,\s*\d{1,4})*"
# Po numerze kolejne po przecinku, ale nie poczatek nastepnego pelnego numeru ("057,2026/10/028").
_YMN = re.compile(r"(?<!\d)(20\d{2}|\d{2})\s*\.?\s*/\s*(\d{1,2})\s*/\s*(\d{1,4}(?:\s*,\s*\d{1,4}(?![\d\s]*/))*)(?!\d)")
_NMY = re.compile(r"(?<!\d)(" + _NUMS + r")\s*/\s*(\d{1,2})\s*/\s*(20\d{2})(?!\d)")


_DOUBLED = re.compile(r"(\d{2,4}\s*/\s*\d{1,2}\s*/\s*\d{1,4})\1")


_KSEF_NO = re.compile(r"\d{10}-\d{8}-[0-9A-F]{12}-[0-9A-F]{2}", re.I)


def _clean_title(title: str) -> str:
    """Numer KSeF bywa sklejony z numerem faktury ("...-A62026/11/006"), a niektore banki sklejaja numer dwa razy
    ("2026/09/0082026/09/008"): rozdzielamy, zeby numer faktury byl czytelny."""
    return _DOUBLED.sub(r"\1 ", _KSEF_NO.sub(" ", title or ""))


def title_refs(title: str) -> set[tuple[int, int, int]]:
    """Numery faktur w tytule przelewu, takze zapisane skrotowo: "2026/10/003,004", "10,11/09/2026", "26/10/029"."""
    out: set[tuple[int, int, int]] = set()
    text = _clean_title(title)
    for y, m, ns in _YMN.findall(text):
        year = int(y) + (2000 if len(y) == 2 else 0)
        for n in re.findall(r"\d+", ns):
            out.add((year, int(m), int(n)))
    for ns, m, y in _NMY.findall(text):
        for n in re.findall(r"\d+", ns):
            out.add((int(y), int(m), int(n)))
    # "11/09/2026" czytane od lewej daloby rok 2011 i numer 2026: takie odrzucamy.
    return {k for k in out if 2015 <= k[0] <= 2099 and 1 <= k[1] <= 12 and 0 < k[2] < 1900}


def _same_buyer(a: Invoice, b: Invoice) -> bool:
    na, nb = re.sub(r"\D", "", a.buyer_nip or ""), re.sub(r"\D", "", b.buyer_nip or "")
    if na and nb:
        return na == nb
    return _compact(a.buyer_name) == _compact(b.buyer_name)


def known_invoices(db: Session, company_id: int) -> list[Invoice]:
    """Wszystkie wystawione faktury firmy (takze zaplacone): do rozpoznania numeru z tytulu i nadawcy."""
    return list(db.scalars(select(Invoice).where(Invoice.company_id == company_id, Invoice.status == "issued",
                                                 Invoice.kind != "correction", Invoice.number.is_not(None))))


def _referenced(tx: BankTransaction, invoices: list[Invoice]) -> tuple[list[Invoice], list[Invoice]]:
    """(dokladnie wpisany numer, numer zapisany inaczej) dla faktur z listy."""
    title_c = _compact(_clean_title(tx.title))
    refs = title_refs(tx.title)
    exact = [i for i in invoices if _number_in_title(i, title_c)]
    fuzzy = [i for i in invoices if i not in exact and refs and invoice_key(i.number) in refs]
    return exact, fuzzy


def match(tx: BankTransaction, invoices: list[Invoice], known: list[Invoice] | None = None) \
        -> tuple[list[Invoice], str, str]:
    """Dopasowanie wplywu: (faktury, stan, po_czym). Stan: auto / suggested / none / out; po_czym: number / buyer / ''.
    `invoices` = faktury do zaplaty, `known` = wszystkie wystawione (domyslnie tylko `invoices`)."""
    if tx.amount <= 0:
        return [], "out", ""
    eps = Decimal("0.01")
    known = invoices if known is None else known
    open_ids = {i.id for i in invoices if i.to_pay > 0}

    # 1. Numer(y) faktury w tytule
    k_exact, k_fuzzy = _referenced(tx, known)
    referenced = k_exact + k_fuzzy
    if referenced:
        opened = [i for i in referenced if i.id in open_ids]
        if not opened:
            # Tytul wskazuje fakture juz zaplacona (np. oznaczona w imporcie z innego programu): nie szukamy innej.
            # Gdy kwota pasuje, to ta sama wplata: przypinamy informacyjnie, bez zmiany kwoty zaplaconej.
            paid_refs = sorted(referenced, key=lambda i: (i.issue_date, i.id))
            total = sum((i.total_gross for i in paid_refs), Decimal("0"))
            same = [i for i in paid_refs if abs(i.total_gross - tx.amount) <= eps]
            if abs(total - tx.amount) <= eps:
                return paid_refs, "settled", "number"
            if same:
                return same[:1], "settled", "number"
            return [], "none", ""
        opened.sort(key=lambda i: (i.issue_date, i.id))
        if len(referenced) > 1:
            # Przelew na kilka faktur: kwota = suma do zaplaty (albo suma brutto, gdy czesc juz oznaczona)
            if abs(sum((i.to_pay for i in opened), Decimal("0")) - tx.amount) <= eps or (
                    len(opened) < len(referenced)
                    and abs(sum((i.total_gross for i in referenced), Decimal("0")) - tx.amount) <= eps):
                return opened, "auto", "number"
        exact = [i for i in k_exact if i.id in open_ids]
        if exact:
            # Najdluzszy numer wygrywa (FV/1/11/2026 vs FV/11/11/2026).
            inv = sorted(exact, key=lambda i: -len(i.number or ""))[0]
            return [inv], ("auto" if tx.amount <= inv.to_pay + eps else "suggested"), "number"
        if len(opened) == 1:
            inv = opened[0]
            buyer = _buyer_match(inv, tx)
            if abs(inv.to_pay - tx.amount) <= eps or (buyer and tx.amount <= inv.to_pay + eps):
                return [inv], "auto", "number"
            if buyer:
                return [inv], "suggested", "number"
        return [], "none", ""

    # 2. i 3. Bez numeru: kwota i nadawca; tylko faktury wystawione najpozniej w dniu wplaty
    cands = [i for i in invoices if i.to_pay > 0 and i.issue_date <= tx.booking_date]
    same_amount = [i for i in cands if abs(i.to_pay - tx.amount) < Decimal("0.005")]
    buyer = [i for i in same_amount if _buyer_match(i, tx)]
    if len(buyer) == 1:
        return [buyer[0]], "auto", "buyer"
    if len(buyer) > 1:
        # Abonament: kilka otwartych faktur tego nabywcy na te sama kwote, tytul bez numeru ("FAK VAT").
        # Wplata nalezy do faktury z miesiaca wplaty; gdy takiej nie ma, propozycja najstarszej z ostatnich
        # 90 dni (nie faktury sprzed lat).
        month = [i for i in buyer if (i.issue_date.year, i.issue_date.month)
                 == (tx.booking_date.year, tx.booking_date.month)]
        if len(month) == 1:
            return month, "auto", "buyer"
        recent = [i for i in buyer if i.issue_date >= tx.booking_date - dt.timedelta(days=90)]
        if recent:
            return [min(recent, key=lambda i: (i.issue_date, i.id))], "suggested", "buyer"
        return [], "none", ""
    if len(same_amount) == 1:
        cand = same_amount[0]
        # Nadawca to wyraznie inny nasz nabywca (np. Wodnik, a faktura TEMIS): bez propozycji.
        if not any(_buyer_match(k, tx) and not _same_buyer(k, cand) for k in known):
            return [cand], "suggested", "amount"
        return [], "none", ""
    # Sam nabywca (wplata czesciowa bez numeru): tylko faktury z ostatnich 90 dni, nie sprzed lat.
    recent = tx.booking_date - dt.timedelta(days=90)
    by_buyer = [i for i in cands if _buyer_match(i, tx) and tx.amount <= i.to_pay + eps and i.issue_date >= recent]
    if len(by_buyer) == 1:
        return [by_buyer[0]], "suggested", "buyer"
    return [], "none", ""


def own_marks(db: Session, company: Company) -> tuple[set[str], set[str]]:
    """(numery wlasnych rachunkow, slowa nazwy firmy) do rozpoznania przelewow wlasnych."""
    from ..models import BankConnection

    accounts = {re.sub(r"\D", "", company.bank_account or "")[-26:]}
    for conn in db.scalars(select(BankConnection).where(BankConnection.company_id == company.id)):
        for a in conn.accounts:
            accounts.add(re.sub(r"\D", "", a.get("iban") or "")[-26:])
    for t in db.scalars(select(BankTransaction.account).where(BankTransaction.company_id == company.id).distinct()):
        accounts.add(re.sub(r"\D", "", t or "")[-26:])
    return {a for a in accounts if len(a) == 26}, _words(company.name)


def other_kind(tx: BankTransaction, own: tuple[set[str], set[str]] | None) -> str | None:
    """'own' (przelew z wlasnego rachunku albo od samej firmy), 'payout' (wyplata z platformy) albo None."""
    if tx.amount <= 0:
        return None
    if own:
        accounts, words = own
        acc = re.sub(r"\D", "", tx.counterparty_account or "")[-26:]
        if len(acc) == 26 and acc in accounts:
            return "own"
        if len(words) >= 2 and words <= _words(tx.counterparty):
            return "own"
    if _PAYOUT.search(_norm(tx.counterparty)):
        return "payout"
    return None


def _set_info(tx: BankTransaction, invs: list[Invoice], state: str) -> None:
    """Stan informacyjny (settled/own/payout): bez ksiegowania na fakturze."""
    tx.extra.clear()
    tx.applied_amount = Decimal("0")
    tx.invoice_id = invs[0].id if (state == "settled" and invs) else None
    tx.state = state


def find_match(tx: BankTransaction, invoices: list[Invoice]) -> tuple[Invoice | None, str]:
    """Zgodnosc wstecz: pierwsza dopasowana faktura i stan."""
    invs, state, _ = match(tx, invoices)
    return (invs[0] if invs else None), state


def _apply(db: Session, actor: str, tx: BankTransaction, invs: Invoice | list[Invoice], state: str) -> None:
    invs = [invs] if isinstance(invs, Invoice) else list(invs)
    left = tx.amount
    tx.extra.clear()
    for n, inv in enumerate(invs):
        amount = max(Decimal("0"), min(left, inv.to_pay))
        left -= amount
        inv.paid = (inv.paid or Decimal("0")) + amount
        if n == 0:
            tx.invoice_id = inv.id
            tx.applied_amount = amount
        else:
            tx.extra.append(BankAllocation(company_id=tx.company_id, invoice_id=inv.id, amount=amount))
        others = f", razem z {', '.join(i.number for i in invs if i is not inv)}" if len(invs) > 1 else ""
        audit(db, actor, "invoice.paid",
              f"{inv.number}: wpłata z banku {calc.format_money(amount)} zł ({tx.booking_date:%d.%m.%Y}, "
              f"{tx.counterparty[:60]}{others})",
              company_id=inv.company_id, entity="invoice", entity_id=inv.id)
        if state == "auto" and amount > 0:
            notify.payment(db, inv, amount, f"{tx.fingerprint}:{inv.id}")
    tx.state = state


def store(db: Session, actor: str, target: Company, rows: list[dict], source: str,
          auto_from: dt.date | None = None) -> dict:
    """Zapisuje operacje (slowniki z polami BankTransaction, w tym fingerprint), pomija powtorzone i od razu
    dopasowuje wplaty do faktur. Uzywane przez import MT940 i przez polaczenie z bankiem (PSD2).
    auto_from: wplaty zaksiegowane w banku wczesniej (stara historia) tylko jako propozycje do zatwierdzenia."""
    added = skipped = auto = suggested = 0
    invoices = open_invoices(db, target.id)
    known = known_invoices(db, target.id)
    own = own_marks(db, target)
    for row in rows:
        if db.scalar(select(BankTransaction.id).where(BankTransaction.company_id == target.id,
                                                     BankTransaction.fingerprint == row["fingerprint"])):
            skipped += 1
            continue
        tx = BankTransaction(
            company_id=target.id, account=row.get("account", "")[:40], booking_date=row["booking_date"],
            value_date=row.get("value_date") or row["booking_date"], amount=row["amount"],
            currency=(row.get("currency") or "PLN")[:3], title=(row.get("title") or "")[:1000],
            counterparty=(row.get("counterparty") or "")[:300],
            counterparty_account=(row.get("counterparty_account") or "")[:40], op_code=(row.get("op_code") or "")[:5],
            bank_ref=(row.get("bank_ref") or "")[:40], fingerprint=row["fingerprint"], source=source[:200],
            state="none", applied_amount=Decimal("0"),
        )
        db.add(tx)
        added += 1
        invs, state, _ = match(tx, invoices, known)
        if state == "auto" and auto_from and tx.booking_date < auto_from:
            state = "suggested"
        if state == "none":
            state = other_kind(tx, own) or "none"
        if state in ("settled", "own", "payout"):
            _set_info(tx, invs, state)
        elif invs and state == "auto":
            _apply(db, actor, tx, invs, "auto")
            auto += 1
            invoices = [i for i in invoices if i.to_pay > 0]
        elif invs:
            tx.invoice_id = invs[0].id
            tx.state = "suggested"
            suggested += 1
        else:
            tx.state = state
    db.flush()
    re_auto, re_sugg = rematch(db, actor, target.id)
    return {"added": added, "skipped": skipped, "auto": auto + re_auto, "suggested": suggested + re_sugg}


REMATCH_DAYS = 120
# Starsze wplaty (np. z pelnej historii po nowej zgodzie banku) nigdy nie ksieguja sie same, tylko propozycje.
AUTO_DAYS = 90


def rematch(db: Session, actor: str, company_id: int) -> tuple[int, int]:
    """Wplywy bez faktury i propozycje z ostatnich miesiecy sprawdza jeszcze raz, bo faktura mogla powstac po wplacie
    (albo przyjsc z importu), a zasady dopasowania mogly sie poprawic. Automatycznie ksieguje tylko, gdy w tytule jest
    numer faktury; dopasowanie po kwocie lub nazwie zostaje propozycja do potwierdzenia. Propozycja, ktora wedlug
    obecnych zasad nie pasuje, wraca do "bez dopasowania"."""
    since = clock.today_local() - dt.timedelta(days=REMATCH_DAYS)
    auto_since = clock.today_local() - dt.timedelta(days=AUTO_DAYS)
    # Wszystkie wplywy bez faktury (takze starsze): rozpoznanie "faktura juz zaplacona / wlasny / platforma".
    # Ksiegowanie i propozycje tylko z ostatnich REMATCH_DAYS dni.
    txs = list(db.scalars(select(BankTransaction).where(
        BankTransaction.company_id == company_id, BankTransaction.state.in_(REVIEW_STATES),
        BankTransaction.amount > 0)
        .order_by(BankTransaction.booking_date, BankTransaction.id)))
    if not txs:
        return 0, 0
    invoices = open_invoices(db, company_id)
    known = known_invoices(db, company_id)
    own = own_marks(db, db.get(Company, company_id))
    auto = suggested = 0
    for tx in txs:
        was = (tx.state, tx.invoice_id)
        invs, state, by = match(tx, invoices, known)
        if state == "none":
            state = other_kind(tx, own) or "none"
        if state in ("settled", "own", "payout"):
            _set_info(tx, invs, state)
            continue
        if tx.booking_date < since:
            continue
        if invs and state == "auto" and by == "number" and tx.booking_date >= auto_since:
            _apply(db, actor, tx, invs, "auto")
            auto += 1
            invoices = [i for i in invoices if i.to_pay > 0]
            continue
        if invs and state in ("auto", "suggested"):
            tx.invoice_id, tx.state = invs[0].id, "suggested"
        else:
            tx.invoice_id, tx.state = None, "none"
        if (tx.state, tx.invoice_id) != was and tx.state == "suggested":
            suggested += 1
    db.flush()
    return auto, suggested


def import_file(db: Session, actor: str, data: bytes, filename: str, company: Company) -> dict:
    """Wczytuje plik MT940. Rachunek z pliku wskazuje firme; gdy nie pasuje do zadnej, uzywa `company`."""
    statements = mt940.parse(data)
    total = {"added": 0, "skipped": 0, "auto": 0, "suggested": 0}
    companies_seen: set[str] = set()
    for st in statements:
        target = company_for_account(db, st.account) or company
        companies_seen.add(target.short_name)
        rows = [dict(account=st.account, booking_date=t.booking_date, value_date=t.value_date, amount=t.amount,
                     currency=st.currency, title=t.title, counterparty=t.counterparty,
                     counterparty_account=t.counterparty_account, op_code=t.op_code, bank_ref=t.bank_ref,
                     fingerprint=t.fingerprint) for t in st.transactions]
        for k, v in store(db, actor, target, rows, filename).items():
            total[k] += v
    summary = (f"Wczytano {filename}: {total['added']} nowych operacji, {total['skipped']} już było, "
               f"{total['auto']} wpłat zaksięgowanych automatycznie, {total['suggested']} propozycji do potwierdzenia.")
    audit(db, actor, "bank.import", summary, company_id=company.id, entity="bank")
    return {**total, "companies": sorted(companies_seen), "summary": summary}


def _get(db: Session, company_id: int, tx_id: int) -> BankTransaction:
    tx = db.get(BankTransaction, tx_id)
    if tx is None or tx.company_id != company_id:
        raise ValueError("Nie ma takiej operacji.")
    return tx


def confirm(db: Session, actor: str, company_id: int, tx_id: int, invoice_id: int | None = None) -> BankTransaction:
    tx = _get(db, company_id, tx_id)
    if tx.state in ("auto", "manual"):
        raise ValueError("Ta wpłata jest już zaksięgowana.")
    if tx.amount <= 0:
        raise ValueError("To nie jest wpłata.")
    inv = db.get(Invoice, invoice_id or tx.invoice_id or 0)
    if inv is None or inv.company_id != company_id or inv.status != "issued":
        raise ValueError("Wybierz wystawioną fakturę tej firmy.")
    if inv.to_pay <= 0:
        raise ValueError(f"Faktura {inv.number} jest już zapłacona.")
    _apply(db, actor, tx, inv, "manual")
    return tx


def undo(db: Session, actor: str, company_id: int, tx_id: int) -> BankTransaction:
    tx = _get(db, company_id, tx_id)
    if tx.state in ("auto", "manual"):
        parts = ([(tx.invoice, tx.applied_amount)] if tx.invoice is not None else []) \
            + [(a.invoice, a.amount) for a in tx.extra if a.invoice is not None]
        for inv, amount in parts:
            inv.paid = max(Decimal("0"), (inv.paid or Decimal("0")) - (amount or Decimal("0")))
            audit(db, actor, "invoice.unpaid",
                  f"{inv.number}: cofnięto wpłatę z banku {calc.format_money(amount)} zł",
                  company_id=inv.company_id, entity="invoice", entity_id=inv.id)
    info = tx.state in ("settled", "own", "payout")
    tx.extra.clear()
    tx.invoice_id = None
    tx.applied_amount = Decimal("0")
    # Cofniete rozpoznanie (np. "to jednak wplata klienta") zostaje do recznego przypisania.
    tx.state = ("check" if info else "none") if tx.amount > 0 else "out"
    return tx


def mark_kind(db: Session, actor: str, company_id: int, tx_id: int, kind: str) -> BankTransaction:
    """Reczne oznaczenie wplywu jako wlasny przelew albo wyplata z platformy (takze cofniecie "To wpłata klienta")."""
    tx = _get(db, company_id, tx_id)
    if kind not in ("own", "payout"):
        raise ValueError("Nieznany rodzaj operacji.")
    if tx.amount <= 0:
        raise ValueError("To nie jest wpłata.")
    if tx.state in ("auto", "manual"):
        raise ValueError("Ta wpłata jest zaksięgowana na fakturze. Najpierw ją cofnij.")
    _set_info(tx, [], kind)
    audit(db, actor, "bank.mark", f"Operacja {tx.booking_date:%d.%m.%Y} {calc.format_money(tx.amount)} zł "
          f"({tx.counterparty[:60]}): {STATES[kind]}", company_id=company_id, entity="bank")
    return tx


def ignore(db: Session, actor: str, company_id: int, tx_id: int) -> BankTransaction:
    tx = _get(db, company_id, tx_id)
    if tx.state in ("auto", "manual"):
        undo(db, actor, company_id, tx_id)
    tx.invoice_id = None
    tx.state = "ignored"
    return tx


def find_invoice_by_number(db: Session, company_id: int, text: str) -> Invoice | None:
    text = (text or "").strip()
    if not text:
        return None
    if text.isdigit():
        inv = db.get(Invoice, int(text))
        if inv is not None and inv.company_id == company_id:
            return inv
    c = _compact(text)
    for inv in db.scalars(select(Invoice).where(Invoice.company_id == company_id, Invoice.status == "issued")):
        if inv.number and _compact(inv.number) == c:
            return inv
    return None


def invoice_bank_payments(db: Session, invoice_id: int) -> list[dict]:
    """Wplaty z banku na fakture: przelewy z invoice_id i czesci przelewow na kilka faktur."""
    rows = [dict(booking_date=t.booking_date, applied_amount=t.applied_amount, counterparty=t.counterparty,
                 state=t.state)
            for t in db.scalars(select(BankTransaction).where(BankTransaction.invoice_id == invoice_id))
            if t.state != "settled"]
    for a in db.scalars(select(BankAllocation).where(BankAllocation.invoice_id == invoice_id)):
        t = a.transaction
        rows.append(dict(booking_date=t.booking_date, applied_amount=a.amount, counterparty=t.counterparty,
                         state=t.state))
    return sorted(rows, key=lambda r: r["booking_date"])


def tx_dict(tx: BankTransaction) -> dict:
    return {
        "id": tx.id, "booking_date": tx.booking_date.isoformat(), "amount": f"{tx.amount:.2f}", "currency": tx.currency,
        "title": tx.title, "counterparty": tx.counterparty, "counterparty_account": tx.counterparty_account,
        "state": tx.state, "state_label": STATES.get(tx.state, tx.state),
        "invoice": tx.invoice.number if tx.invoice else None, "invoice_id": tx.invoice_id,
        "other_invoices": [{"invoice": a.invoice.number if a.invoice else None, "invoice_id": a.invoice_id,
                            "amount": f"{a.amount:.2f}"} for a in tx.extra],
        "applied_amount": f"{(tx.applied_amount or 0):.2f}",
    }
