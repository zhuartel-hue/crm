"""Proba generalna nocnych faktur cyklicznych NA PANELU TESTOWYM (kopia danych z produkcji).

Robi dokladnie to, co zadanie w tle o 1:38 (recurring.run_due), z dwiema podmianami:
- mail nie wychodzi: zamiast serwera SMTP zapisujemy gotowa wiadomosc .eml (taka, jaka dostalby klient),
- KSeF nie wysyla: budujemy XML FA(3) dla kazdej faktury i (jesli jest schemat) sprawdzamy go ze schematem MF.
Na produkcji skrypt odmawia pracy.

Uruchomienie na panelu testowym (katalog aplikacji):
    python scripts/proba_cykliczne.py --dzien 2026-12-01 --wynik /tmp/proba-cykliczne
"""
from __future__ import annotations

import argparse
import datetime as dt
import sys
from email import policy
from email.parser import BytesParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dzien", required=True, help="dzien przebiegu, np. 2026-12-01")
    ap.add_argument("--wynik", required=True, help="katalog na .eml, .pdf, .xml i raport")
    a = ap.parse_args(argv)

    from sqlalchemy import func, select

    from app import config, pdf, recurring
    from app.db import SessionLocal
    from app.ksef import fa3
    from app.ksef import service as ksef
    from app.mail import service as mail
    from app.models import Invoice, RecurringInvoice
    from app.online_pay import service as online_pay

    if not config.TEST_PANEL:
        print("To nie jest panel testowy. Przerywam: proba ma nie dotykac prawdziwych klientow.", file=sys.stderr)
        return 2
    day = dt.date.fromisoformat(a.dzien)
    out = Path(a.wynik)
    out.mkdir(parents=True, exist_ok=True)

    class FakeSmtp:
        def send_message(self, msg):
            fname = out / f"mail-{len(list(out.glob('mail-*.eml'))) + 1:02d}.eml"
            fname.write_bytes(msg.as_bytes())

        def quit(self):
            pass

    def no_imap(acc):
        raise OSError("proba: bez kopii w wyslanych")

    schema = None
    xsd = ROOT / "tests" / "ksef_xsd" / "schemat_FA(3)_v1-0E.xsd"
    if xsd.exists():
        from lxml import etree
        schema = etree.XMLSchema(etree.parse(str(xsd)))
    xml_ok: dict[int, str] = {}

    def fake_ksef_send(db, actor, invoice_id):
        inv = db.get(Invoice, invoice_id)
        xml = ksef.preview_xml(inv) if hasattr(ksef, "preview_xml") else fa3.build(inv)
        (out / f"ksef-{(inv.number or str(inv.id)).replace('/', '-')}.xml").write_bytes(xml)
        if schema is not None:
            from lxml import etree
            ok = schema.validate(etree.fromstring(xml))
            xml_ok[inv.id] = "XML zgodny ze schematem MF" if ok else f"XML NIEZGODNY: {schema.error_log.last_error}"
        else:
            xml_ok[inv.id] = "XML zbudowany (brak schematu do sprawdzenia)"
        return inv

    mail.connect_smtp = lambda acc: FakeSmtp()
    mail.connect_imap = no_imap
    ksef.send = fake_ksef_send

    lines = []
    with SessionLocal() as db:
        due = db.scalars(select(RecurringInvoice).where(RecurringInvoice.active, RecurringInvoice.invoicing,
                                                        RecurringInvoice.next_date <= day)
                         .order_by(RecurringInvoice.number)).all()
        due_ids = [r.id for r in due]
        before = {r.id: r.next_date for r in due}
        last_no = db.scalar(select(Invoice.number).where(Invoice.number.is_not(None), Invoice.kind == "vat")
                            .order_by(Invoice.issue_date.desc(), Invoice.id.desc()).limit(1))
        lines.append(f"Dzien przebiegu: {day}. Umow do wystawienia: {len(due)}. Ostatnia faktura VAT przed: {last_no}")
        if due:
            integ = online_pay.active(db, due[0].company)
            lines.append("PayU: " + ("nie podlaczone/wylaczone, w mailach na produkcji NIE bedzie linku" if integ is None
                                     else ("tryb TESTOWY (sandbox): na produkcji link NIE trafi do klientow"
                                           if online_pay.is_sandbox(integ) else "tryb produkcyjny: link trafi do klientow")))
        made = recurring.run_due(db, today=day)
        lines.append(f"Utworzonych faktur: {made}")
        lines.append("")
        lines.append("numer umowy\tfaktura\tnabywca\tnetto\tbrutto\tdo kogo mail\tPDF\tlink platnosci w mailu\tKSeF\tnastepny termin\tblad")
        for rid in due_ids:
            r = db.get(RecurringInvoice, rid)
            inv = db.scalars(select(Invoice).where(Invoice.recurring_id == rid, Invoice.sale_date == before[rid])
                             .order_by(Invoice.id.desc()).limit(1)).first()
            if inv is None:
                lines.append(f"{r.number}\tBRAK FAKTURY\t{r.buyer_name}\t\t\t{r.email_to}\t\t\t\t{r.next_date}\t{r.last_error}")
                continue
            pdf_name = out / f"{(inv.number or str(inv.id)).replace('/', '-')}.pdf"
            pdf_name.write_bytes(pdf.render_invoice(inv))
            link = "?"
            for eml in out.glob("mail-*.eml"):
                msg = BytesParser(policy=policy.default).parsebytes(eml.read_bytes())
                if inv.number and inv.number in str(msg["Subject"] or "") + str(msg.get_body(("plain",)).get_content()):
                    part = msg.get_body(("html", "plain")).get_content()
                    link = "tak" if "/zaplac/" in part else "nie"
                    eml.rename(out / f"mail-{inv.number.replace('/', '-')}.eml")
                    break
            lines.append("\t".join(str(x) for x in (
                r.number, inv.number, inv.buyer_name, inv.total_net, inv.total_gross, r.email_to,
                "ok", link, xml_ok.get(inv.id, "nie dotyczy (kontrahent bez auto-KSeF albo KSeF wylaczony)"),
                r.next_date, r.last_error or "")))
        total = db.scalar(select(func.count()).select_from(Invoice).where(Invoice.recurring_id.in_(due_ids),
                                                                         Invoice.sale_date == day)) or 0
        lines.append("")
        lines.append(f"Faktur za {day} po przebiegu: {total}. Drugi przebieg tego samego dnia: "
                     f"{recurring.run_due(db, today=day)} nowych (ma byc 0).")
    report = "\n".join(lines)
    (out / "raport.tsv").write_text(report, encoding="utf-8")
    print(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
