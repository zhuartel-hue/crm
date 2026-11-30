"""Sprawdzenie NA PRODUKCJI przed nocnym przebiegiem faktur cyklicznych. Tylko odczyt: nic nie wystawia, nic nie
wysyla do klientow ani do KSeF (KSeF: samo logowanie). Wszystko w jednej transakcji, cofnietej na koncu.

    python scripts/sprawdz_cykliczne_prod.py --dzien 2026-12-01 --nip 5551859956
"""
from __future__ import annotations

import argparse
import datetime as dt
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

OK, BAD = "✓", "✗"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dzien", required=True)
    ap.add_argument("--nip", required=True)
    a = ap.parse_args(argv)
    day = dt.date.fromisoformat(a.dzien)

    from sqlalchemy import select

    from app import config, numbering, pdf, recurring
    from app.db import SessionLocal
    from app.ksef import service as ksef
    from app.models import Company, Invoice, MailAccount, RecurringInvoice
    from app.online_pay import service as online_pay

    res: list[tuple[str, str, str]] = []

    def add(ok: bool, what: str, detail: str = "") -> None:
        res.append((OK if ok else BAD, what, detail))

    email_re = re.compile(r"^[^@\s,;]+@[^@\s,;]+\.[^@\s,;]+$")
    with SessionLocal() as db:
        company = db.scalar(select(Company).where(Company.nip == re.sub(r"\D", "", a.nip)))
        if company is None:
            print("Brak firmy o tym NIP")
            return 2
        add(not config.TEST_PANEL, "To jest produkcja", "panel testowy!" if config.TEST_PANEL else "")

        # 1. Umowy na ten dzien
        all_active = db.scalars(select(RecurringInvoice).where(RecurringInvoice.company_id == company.id,
                                                               RecurringInvoice.active, RecurringInvoice.invoicing)
                                .order_by(RecurringInvoice.next_date, RecurringInvoice.number)).all()
        due = [r for r in all_active if r.next_date <= day]
        later = [r for r in all_active if r.next_date > day]
        print(f"Umowy wystawiajace faktury: {len(all_active)}; w nocy {day}: {len(due)}; pozniej: {len(later)}")
        for r in later:
            print(f"  pozniej: {r.number} {r.buyer_name} -> {r.next_date}")
        overdue = [r for r in due if r.next_date < day]
        add(not overdue, "Żadna umowa nie ma zaległego terminu (nie powstaną faktury za poprzednie miesiące)",
            ", ".join(f"{r.number} {r.next_date}" for r in overdue))
        print("\nnumer\tnabywca\tnetto\tbrutto\ttryb\tskrzynka\tmail do\tKSeF auto\tproblemy")
        problems = 0
        for r in due:
            t = recurring.totals(r)
            acc = r.mail_account if r.mail_account and r.mail_account.active else db.scalar(
                select(MailAccount).where(MailAccount.company_id == company.id, MailAccount.active)
                .order_by(MailAccount.id).limit(1))
            c = r.contractor
            p = []
            if r.mode != "send":
                p.append(f"tryb {r.mode}")
            if acc is None:
                p.append("brak skrzynki")
            if not email_re.match((r.email_to or "").strip()):
                p.append("zly adres e-mail")
            if c is None:
                p.append("bez kontrahenta")
            elif not c.ksef_auto:
                p.append("kontrahent bez auto-KSeF")
            if not recurring.items(r) or t["gross"] <= 0:
                p.append("brak pozycji/kwoty")
            if r.end_date and r.end_date < day:
                p.append("po dacie konca")
            problems += bool(p)
            print("\t".join(str(x) for x in (r.number, r.buyer_name, t["net"], t["gross"], r.mode,
                                             acc.email if acc else "-", r.email_to, c.ksef_auto if c else "-",
                                             ", ".join(p))))
        add(problems == 0, f"Każda z {len(due)} umów ma tryb „wystaw i wyślij”, skrzynkę, poprawny mail, kontrahenta "
            "z KSeF i kwotę", f"{problems} z problemem" if problems else "")

        # 2. Zadanie w tle
        mins = config.RECURRING_CHECK_MINUTES
        bg = getattr(config, "BACKGROUND_JOBS", "app")
        add(mins > 0, "Automat faktur cyklicznych jest włączony",
            f"co {mins} min, zadania w tle: {bg}" if mins > 0 else "RECURRING_CHECK_MINUTES=0")

        # 3. KSeF: tylko logowanie
        if not ksef.enabled(company):
            add(False, "KSeF włączony dla firmy", f"ksef_env={company.ksef_env}")
        else:
            try:
                ksef._client(company).authenticate()
                add(True, "Logowanie do KSeF działa", f"{company.ksef_env}, {company.ksef_auth}")
            except Exception as e:  # noqa: BLE001
                add(False, "Logowanie do KSeF działa", str(e)[:200])

        # 4. PayU i PDF na ostatniej wystawionej fakturze tej firmy (w cofanej transakcji)
        inv = db.scalars(select(Invoice).where(Invoice.company_id == company.id, Invoice.status == "issued",
                                               Invoice.kind == "vat").order_by(Invoice.id.desc()).limit(1)).first()
        integ = online_pay.active(db, company)
        if integ is None:
            add(False, "PayU podłączone", "brak aktywnej integracji albo moduł wyłączony")
        else:
            add(not online_pay.is_sandbox(integ), "PayU w trybie produkcyjnym (link trafi do klientów)",
                "tryb testowy" if online_pay.is_sandbox(integ) else "")
        add(bool(config.PUBLIC_URL), "Adres programu dla linków w mailach", config.PUBLIC_URL or "brak PUBLIC_URL")
        if inv is not None:
            url = online_pay.link_for_mail(db, company, config.PUBLIC_URL, invoice=inv) if config.PUBLIC_URL else ""
            payable = online_pay.invoice_payable(inv)
            add(bool(url) or not payable, "Link do płatności powstaje dla faktury",
                f"{inv.number}: {url[:60] if url else ('opłacona, link niepotrzebny' if not payable else 'BRAK')}")
            html = pdf.render_invoice_html(inv)
            seller_ok = company.nip in re.sub(r"\D", "", html) and (company.name.split()[0] in html)
            add(seller_ok, "PDF: dane sprzedawcy (nazwa, NIP) na fakturze", f"{company.name}, NIP {company.nip}")
            data = pdf.render_invoice(inv)
            add(data[:4] == b"%PDF" and len(data) > 5000, "PDF faktury się generuje", f"{len(data) // 1024} KB")

        # 5. Numeracja: jaki numer dostanie pierwsza faktura (podglad, cofany)
        seq, number = numbering.next_number(db, company, "vat", day)
        add(True, "Pierwszy numer faktury w nocy", number)
        db.rollback()

    print()
    for mark, what, detail in res:
        print(f"{mark} {what}" + (f" ({detail})" if detail else ""))
    return 0 if all(m == OK for m, _, _ in res) else 1


if __name__ == "__main__":
    sys.exit(main())
