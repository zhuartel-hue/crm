"""Platnosci online: link do zaplaty, rozpoczecie platnosci u operatora, potwierdzenie i zapis wplaty.

Kazda firma podlacza WLASNE konto PayU (Ustawienia -> Platnosci online), wiec pieniadze ida prosto do niej.
Tryb testowy (piaskownica PayU) dziala od razu na publicznym punkcie testowym, bez zakladania konta.
Platnosc testowa na produkcji nie zapisuje wplaty na fakturze (to nie sa prawdziwe pieniadze);
na panelu testowym zapisuje, zeby mozna bylo sprawdzic caly obieg.
"""
from __future__ import annotations

import datetime as dt
import re
import logging
import secrets
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import calc, config, features, payments
from ..integrations.common import secrets_of
from ..models import Company, Integration, Invoice, OnlinePayment, Order, Organisation, PayLink
from ..services import audit
from . import payu

log = logging.getLogger("sygnavo.platnosci")
PAYABLE_INVOICE_KINDS = ("vat", "final", "advance", "proforma")


def now() -> dt.datetime:
    return dt.datetime.now(dt.UTC).replace(tzinfo=None)


def integration(db: Session, company_id: int) -> Integration | None:
    return db.scalar(select(Integration).where(Integration.company_id == company_id, Integration.kind == "payu")
                     .order_by(Integration.id))


def module_on(db: Session, company: Company) -> bool:
    org = db.get(Organisation, company.organisation_id) if company.organisation_id else None
    return features.enabled(org, "platnosci_online")


def active(db: Session, company: Company) -> Integration | None:
    """Podlaczone i wlaczone konto PayU firmy (albo None, gdy firma nie przyjmuje platnosci online)."""
    integ = integration(db, company.id)
    if integ is None or integ.state != "active" or not module_on(db, company):
        return None
    return integ


def keys_of(integ: Integration) -> dict:
    if integ.settings.get("public_sandbox"):
        return dict(payu.PUBLIC_SANDBOX)
    k = secrets_of(integ)
    k["pos_id"] = integ.settings.get("pos_id", "")
    return k


def is_sandbox(integ: Integration) -> bool:
    return bool(integ.settings.get("sandbox", True))


def for_clients(integ: Integration) -> bool:
    """Czy link trafia do klientow (mail, PDF). Tryb testowy na produkcji: nie, tylko podglad z faktury."""
    return not is_sandbox(integ) or config.TEST_PANEL


# --- dokument i kwota

def invoice_payable(inv: Invoice) -> bool:
    return inv.status == "issued" and inv.kind in PAYABLE_INVOICE_KINDS and inv.to_pay > 0


def order_payable(o: Order) -> bool:
    return o.direction == "sale" and o.payment_status != "paid" and (o.total_gross or 0) > 0 and o.status != "cancelled"


def due(link: PayLink) -> Decimal:
    if link.invoice is not None:
        return calc.money(max(link.invoice.to_pay, Decimal("0"))) if invoice_payable(link.invoice) else Decimal("0")
    if link.order is not None:
        return calc.money(link.order.total_gross) if order_payable(link.order) else Decimal("0")
    return Decimal("0")


def doc_label(link: PayLink) -> str:
    if link.invoice is not None:
        return f"{link.invoice.kind_label} {link.invoice.display_number}"
    if link.order is not None:
        return f"Zamówienie {link.order.number or '#' + str(link.order.id)}"
    return "Dokument"


def buyer_email(link: PayLink) -> str:
    c = (link.invoice.contractor if link.invoice is not None else link.order.contractor if link.order else None)
    email = (getattr(c, "invoice_to", "") or getattr(c, "email", "") or "") if c else ""
    return email.split(",")[0].strip()


def ensure_link(db: Session, *, invoice: Invoice | None = None, order: Order | None = None) -> PayLink:
    doc = invoice or order
    q = select(PayLink).where(PayLink.invoice_id == invoice.id) if invoice else select(PayLink).where(PayLink.order_id == order.id)
    link = db.scalar(q)
    if link is None:
        link = PayLink(company_id=doc.company_id, token=secrets.token_urlsafe(18),
                       invoice_id=invoice.id if invoice else None, order_id=order.id if order else None)
        db.add(link)
        db.flush()
    return link


def link_url(base_url: str, link: PayLink) -> str:
    return f"{base_url.rstrip('/')}/zaplac/{link.token}"


def link_for_mail(db: Session, company: Company, base_url: str, *, invoice: Invoice | None = None,
                  order: Order | None = None) -> str:
    """Adres strony platnosci do wstawienia w mail, albo "" (firma bez platnosci online, dokument oplacony)."""
    integ = active(db, company)
    if integ is None or not for_clients(integ):
        return ""
    if invoice is not None and not invoice_payable(invoice):
        return ""
    if order is not None and not order_payable(order):
        return ""
    if invoice is None and order is None:
        return ""
    return link_url(base_url, ensure_link(db, invoice=invoice, order=order))


def pay_line(url: str) -> str:
    return f"Możesz zapłacić od razu online (BLIK, szybki przelew, karta): {url}"


def insert_into_body(body: str, url: str) -> str:
    """Dopisuje do tresci maila akapit z linkiem (przed "Pozdrawiam", jesli jest)."""
    if not url or url in body:
        return body
    line = pay_line(url)
    for mark in ("\n\nPozdrawiam", "\n\nZ poważaniem"):
        if mark in body:
            return body.replace(mark, f"\n\n{line}{mark}", 1)
    return body.rstrip() + f"\n\n{line}\n"


def pay_button_html(url: str) -> str:
    """Wyrazny przycisk "Zaplac online" do maila HTML (style w atrybutach, bo programy pocztowe pomijaja CSS)."""
    import html as _h
    u = _h.escape(url)
    return ('<p style="margin:18px 0">'
            f'<a href="{u}" style="display:inline-block;background:#16a34a;color:#ffffff;font-weight:bold;'
            'font-size:16px;padding:11px 26px;border-radius:6px;text-decoration:none">Zapłać online</a><br>'
            '<span style="font-size:12px;color:#666">BLIK, szybki przelew, karta. Jeśli przycisk nie działa: '
            f'<a href="{u}" style="color:#666">{u}</a></span></p>')


def insert_into_html(body_html: str, url: str) -> str:
    """Dopisuje do tresci HTML przycisk "Zaplac online" (gdy tresci nie ma jeszcze linku)."""
    if not url or not (body_html or "").strip() or url in body_html:
        return body_html
    # Nad podpisem osoby ({podpis}), inaczej przed "Pozdrawiam" (nad stopka); bez pozdrowienia na koncu tresci.
    i = body_html.find("<div data-podpis")
    if i >= 0:
        return body_html[:i] + pay_button_html(url) + body_html[i:]
    m = re.search(r"(?:<br\s*/?>\s*)*(Pozdrawiam|Z poważaniem)", body_html)
    if m:
        return body_html[:m.start()] + pay_button_html(url) + body_html[m.start(1):]
    return body_html + pay_button_html(url)


def text_to_html_with_button(body: str, url: str) -> str:
    """Tekst maila (z akapitem z insert_into_body) jako HTML, w ktorym akapit z linkiem jest przyciskiem."""
    import html as _h
    out = _h.escape(body or "", quote=False).replace("\r\n", "\n").replace("\n", "<br>")
    if not url:
        return out
    line = _h.escape(pay_line(url), quote=False)
    for chunk in ("<br>" + line + "<br><br>", "<br>" + line + "<br>", line + "<br>", line):  # akapit <p> ma wlasne odstepy
        if chunk in out:
            return out.replace(chunk, pay_button_html(url), 1)
    return out


def ensure_pdf_link(db: Session, inv: Invoice) -> None:
    """Przed wydrukiem PDF: zaklada link do zaplaty, zeby przycisk "Zaplac online" byl na kazdej
    wystawionej, nieoplaconej fakturze firmy z prawdziwym PayU (nie tylko na wyslanej mailem).
    Tylko flush: zapis (commit) robi wywolujacy."""
    if inv is None or inv.id is None or not config.PUBLIC_URL or not invoice_payable(inv):
        return
    company = db.get(Company, inv.company_id)
    integ = active(db, company) if company is not None else None
    if integ is not None and for_clients(integ):
        ensure_link(db, invoice=inv)


def pdf_pay_url(inv: Invoice) -> str:
    """Link do zaplaty na PDF faktury: tylko istniejacy link (zalozony przy mailu), firma z wlaczonym PayU."""
    from sqlalchemy.orm import object_session

    db = object_session(inv)
    if db is None or inv.id is None or not config.PUBLIC_URL or not invoice_payable(inv):
        return ""
    company = db.get(Company, inv.company_id)
    integ = active(db, company) if company is not None else None
    if integ is None or not for_clients(integ):
        return ""
    link = db.scalar(select(PayLink).where(PayLink.invoice_id == inv.id))
    return link_url(config.PUBLIC_URL, link) if link else ""


def view_info(db: Session, base_url: str, *, invoice: Invoice | None = None, order: Order | None = None) -> dict:
    """Dane ramki "Platnosc online" na fakturze / zamowieniu."""
    doc = invoice or order
    company = db.get(Company, doc.company_id)
    info = {"module": module_on(db, company), "integ": integration(db, company.id), "url": "", "payable": False,
            "attempts": []}
    info["payable"] = invoice_payable(invoice) if invoice is not None else order_payable(order)
    q = select(PayLink).where(PayLink.invoice_id == invoice.id) if invoice else select(PayLink).where(PayLink.order_id == order.id)
    link = db.scalar(q)
    if info["payable"] and active(db, company) is not None:
        link = link or ensure_link(db, invoice=invoice, order=order)
        db.commit()
    if link is not None:
        info["url"] = link_url(base_url, link)
        info["attempts"] = list(db.scalars(select(OnlinePayment).where(OnlinePayment.link_id == link.id)
                                           .order_by(OnlinePayment.id.desc()).limit(10)))
    info["sandbox"] = bool(info["integ"] and is_sandbox(info["integ"]))
    return info


# --- platnosc

def start(db: Session, link: PayLink, *, method: str, base_url: str, customer_ip: str) -> str:
    """Zaklada platnosc u operatora i zwraca adres, na ktory przekierowac klienta."""
    integ = active(db, link.company)
    if integ is None:
        raise payu.PayUError("Ta firma nie przyjmuje teraz płatności online. Zapłać przelewem na konto z faktury.")
    amount = due(link)
    if amount <= 0:
        raise payu.PayUError("Ten dokument jest już opłacony.")
    p = OnlinePayment(company_id=link.company_id, link_id=link.id, integration_id=integ.id, provider="payu",
                      ext_id=f"SYG-{link.id}-{secrets.token_hex(6)}", method="blik" if method == "blik" else "wszystkie",
                      amount=amount, sandbox=is_sandbox(integ))
    db.add(p)
    db.flush()
    root = base_url.rstrip("/")
    res = payu.create_order(keys_of(integ), p.sandbox, ext_id=p.ext_id, amount=amount,
                            description=f"{doc_label(link)} – {link.company.name}"[:200],
                            notify_url=f"{root}/zaplac/powiadomienie/{p.ext_id}",
                            continue_url=f"{root}/zaplac/{link.token}/powrot?p={p.ext_id}",
                            customer_ip=customer_ip, buyer_email=buyer_email(link), method=p.method)
    p.provider_order_id = res["order_id"]
    p.state = "pending"
    db.commit()
    return res["redirect"]


def apply_status(db: Session, p: OnlinePayment, provider_status: str) -> None:
    """Ustawia stan proby; przy "paid" (pierwszy raz) zapisuje wplate na fakturze / oplacenie zamowienia."""
    p.provider_status = provider_status[:30]
    new = payu.STATES.get(provider_status, p.state)
    if p.state == "paid" or new == p.state:
        return
    p.state = new
    if new != "paid":
        return
    p.paid_at = now()
    link = p.link
    real = not p.sandbox or config.TEST_PANEL
    tag = " (TEST, piaskownica PayU)" if p.sandbox else ""
    if link.invoice is not None and real and link.invoice.status == "issued":
        inv = link.invoice
        pay = payments.add_payment(db, inv, p.amount, date=p.paid_at.date(), method="online",
                                   note=f"PayU {p.provider_order_id}{tag}"[:200])
        db.flush()
        p.payment_id = pay.id
        from .. import notify
        notify.payment(db, inv, p.amount, f"online:{p.id}")
    elif link.order is not None and real:
        link.order.payment_status = "paid"
    audit(db, "PayU", "online_payment.paid", f"Płatność online {calc.format_money(p.amount)} zł za {doc_label(link)}{tag}",
          company_id=p.company_id, entity="invoice" if link.invoice_id else "order",
          entity_id=link.invoice_id or link.order_id)


def refresh(db: Session, p: OnlinePayment) -> None:
    """Dopytuje operatora o stan (gdy klient wraca ze strony platnosci szybciej niz powiadomienie)."""
    if p.state in ("paid", "cancelled", "failed") or not p.provider_order_id:
        return
    integ = db.get(Integration, p.integration_id) if p.integration_id else None
    if integ is None:
        return
    try:
        o = payu.get_order(keys_of(integ), p.sandbox, p.provider_order_id)
    except payu.PayUError as e:
        log.warning("PayU: nie odczytano stanu %s: %s", p.ext_id, e)
        return
    if o.get("ext_id") and o["ext_id"] != p.ext_id:
        return
    apply_status(db, p, o.get("status", ""))
    db.commit()


def notification(db: Session, ext_id: str, body: bytes, signature: str, data: dict) -> bool:
    """Powiadomienie od PayU. Sprawdza podpis kluczem firmy, potem stan i tak dopytuje PayU (nie ufamy tresci)."""
    p = db.scalar(select(OnlinePayment).where(OnlinePayment.ext_id == ext_id))
    if p is None:
        return False
    integ = db.get(Integration, p.integration_id) if p.integration_id else None
    if integ is None or not payu.signature_ok(body, signature, keys_of(integ).get("md5", "")):
        log.warning("PayU: zly podpis powiadomienia %s", ext_id)
        return False
    order = data.get("order") or {}
    if order.get("extOrderId") and order["extOrderId"] != p.ext_id:
        return False
    if order.get("orderId") and not p.provider_order_id:
        p.provider_order_id = str(order["orderId"])[:64]
    if order.get("status"):
        apply_status(db, p, order["status"])
    db.commit()
    return True
