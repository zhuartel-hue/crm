"""Faktury cykliczne: harmonogram i tworzenie faktur (szkic, wystawienie albo wystawienie z wysylka mailem).

W nazwach pozycji i uwagach mozna uzyc {okres} (11/2026), {miesiac} (listopad 2026) i {rok} (2026):
program wpisze okres, za ktory jest faktura.
"""
from __future__ import annotations

import calendar
import datetime as dt
import json
import logging
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import clock
from . import calc, mail_templates, pdf, recipient
from .models import (PAYMENT_METHODS, RECURRING_INTERVALS, RECURRING_MODES, VAT_RATES, Contractor, EmailTemplate,
                     Invoice, MailAccount, Product, RecurringInvoice)
from .services import ServiceError, audit, create_invoice_draft, issue_invoice

log = logging.getLogger("sygnavo.recurring")
MONTHS = ["styczeń", "luty", "marzec", "kwiecień", "maj", "czerwiec", "lipiec", "sierpień", "wrzesień",
          "październik", "listopad", "grudzień"]


def day_in_month(year: int, month: int, day: int) -> dt.date:
    last = calendar.monthrange(year, month)[1]
    return dt.date(year, month, last if day <= 0 or day > last else day)


def add_months(d: dt.date, months: int, day: int) -> dt.date:
    m = d.month - 1 + months
    return day_in_month(d.year + m // 12, m % 12 + 1, day)


def first_date(start: dt.date, day: int) -> dt.date:
    """Pierwszy termin: dzien `day` w miesiacu startu, a jesli juz minal, w nastepnym."""
    d = day_in_month(start.year, start.month, day)
    return d if d >= start else add_months(d, 1, day)


def period_ctx(d: dt.date) -> dict:
    return {"okres": f"{d:%m/%Y}", "miesiac": f"{MONTHS[d.month - 1]} {d.year}", "rok": str(d.year)}


def fill(text: str, d: dt.date) -> str:
    return mail_templates.render(text, period_ctx(d))


def items(r: RecurringInvoice) -> list[dict]:
    try:
        return json.loads(r.items_json or "[]")
    except ValueError:
        return []


def set_items(db: Session, r: RecurringInvoice, names, qtys, units, prices, rates, product_ids, required: bool = True) -> None:
    out = []
    for k, name in enumerate(names):
        name = (name or "").strip()
        if not name:
            continue
        n = len(out) + 1
        qty = calc.parse_decimal(qtys[k] if k < len(qtys) else "1", Decimal("1"))
        price = calc.parse_decimal(prices[k] if k < len(prices) else "", None)
        if qty is None or qty <= 0:
            raise ValueError(f"Pozycja {n}: ilość musi być większa od zera.")
        if price is None:
            raise ValueError(f"Pozycja {n}: podaj cenę.")
        rate = (rates[k] if k < len(rates) else "") or "23"
        if rate not in VAT_RATES:
            raise ValueError(f"Pozycja {n}: stawka VAT jedna z {', '.join(VAT_RATES)}.")
        pid = product_ids[k] if k < len(product_ids) else ""
        product = db.get(Product, int(pid)) if str(pid).isdigit() else None
        if product is not None and product.company_id != r.company_id:
            product = None
        if product is not None and product.label == name:
            name = product.name
        out.append(dict(name=name[:500], quantity=str(qty), unit=((units[k] if k < len(units) else "") or "szt.")[:10],
                        unit_price=str(price), vat_rate=rate, product_id=product.id if product else None))
    if not out and required:
        raise ValueError("Dodaj przynajmniej jedną pozycję.")
    r.items_json = json.dumps(out, ensure_ascii=False)


def totals(r: RecurringInvoice) -> dict:
    net = vat = gross = Decimal("0")
    for it in items(r):
        line = calc.vat_line(Decimal(it["quantity"]), Decimal(it["unit_price"]), it["vat_rate"], r.prices_gross)
        net, vat, gross = net + line.net, vat + line.vat, gross + line.gross
    return dict(net=net, vat=vat, gross=gross)


def schedule(r: RecurringInvoice, count: int = 6) -> list[dt.date]:
    out, d = [], r.next_date
    while d and len(out) < count and (r.end_date is None or d <= r.end_date):
        out.append(d)
        d = add_months(d, r.interval_months, r.day_of_month)
    return out


def validate(r: RecurringInvoice) -> None:
    if not r.name.strip():
        r.name = (r.number and f"Umowa {r.number}") or ""
    if not r.name.strip():
        raise ValueError("Podaj nazwę albo numer umowy.")
    if r.start_date and r.end_date and r.end_date < r.start_date:
        raise ValueError("Umowa kończy się przed datą rozpoczęcia.")
    if not r.contractor_id and not r.buyer_name.strip():
        raise ValueError("Wybierz kontrahenta albo wpisz nabywcę.")
    err = recipient.problem(r)  # odbiorca JST bez NIP: blad przy zapisie umowy, a nie przy wystawianiu faktury
    if err:
        raise ValueError(err)
    if r.interval_months not in RECURRING_INTERVALS:
        raise ValueError("Wybierz częstotliwość.")
    if r.mode not in RECURRING_MODES:
        raise ValueError("Wybierz, co program ma robić.")
    if r.payment_method not in PAYMENT_METHODS:
        r.payment_method = "transfer"
    if r.invoicing and r.active and r.end_date and r.end_date < r.next_date:
        raise ValueError("Data końca umowy jest przed najbliższą fakturą.")
    if r.invoicing and r.mode == "send" and not r.email_to.strip():
        raise ValueError("Przy wysyłce mailem podaj adres e-mail klienta.")


def invoice_notes(r: RecurringInvoice, when: dt.date) -> str:
    """Uwagi na fakturze: numer umowy (z data zawarcia) i uwagi z umowy."""
    head = ""
    if r.number:
        head = f"Na podstawie umowy nr {r.number}" + (f" z dnia {r.signed_date:%d.%m.%Y}" if r.signed_date else "") + "."
    return "\n".join(x for x in (head, fill(r.notes, when).strip()) if x)


def end_contract(r: RecurringInvoice, today: dt.date | None = None) -> None:
    """Konczy umowe: bez kolejnych faktur; data konca = dzis, jesli nie byla wczesniejsza."""
    today = today or clock.today_local()
    if r.end_date is None or r.end_date > today:
        r.end_date = today
    r.active = False
    r.contract_status = "expired"


AUTO_EXPIRE_ACTION = "recurring.auto_expire"


def expire_ended(db: Session, today: dt.date | None = None) -> int:
    """Umowy, ktorym minela data konca, dostaja status "wygasla" (wlasciciel, 2.12.2026).
    Fakturowanie dziala jak dotad (faktury konczy data konca albo "Zakoncz umowe"); umowa, ktorej kolejny termin
    wypada po minionej dacie konca, dostaje active=False, tak jak po ostatniej fakturze w generate.
    Raz na date konca: gdy ktos potem recznie przywroci inny status, program go nie nadpisze.
    Umowy z wlasnym statusem z grupy "zakonczona" zostaja bez zmian."""
    from zoneinfo import ZoneInfo

    from . import offer_statuses as ost
    from .models import AuditLog
    today = today or dt.datetime.now(ZoneInfo("Europe/Warsaw")).date()
    touched: set[int] = set()
    # Termin kolejnej faktury po dacie konca, a umowa juz minela: kolejnej faktury nie bedzie (jak w generate),
    # wiec lista, karta i zapis umowy maja widziec umowe jako zakonczona.
    for r in db.scalars(select(RecurringInvoice).where(RecurringInvoice.active, RecurringInvoice.end_date.is_not(None),
                                                       RecurringInvoice.end_date < today,
                                                       RecurringInvoice.next_date > RecurringInvoice.end_date)).all():
        _end_invoicing(db, r)
        touched.add(r.id)
    rows = db.scalars(select(RecurringInvoice).where(RecurringInvoice.end_date.is_not(None),
                                                     RecurringInvoice.end_date < today,
                                                     RecurringInvoice.contract_status != "expired")
                      .order_by(RecurringInvoice.id)).all()
    for r in rows:
        cfg = ost.find(db, r.company_id, r.contract_status, "contract")
        if cfg is not None and cfg.get("group") == "end":
            continue
        mark = f"data końca {r.end_date:%d.%m.%Y}"
        done = db.scalar(select(AuditLog.id).where(AuditLog.action == AUTO_EXPIRE_ACTION, AuditLog.entity == "recurring",
                                                   AuditLog.entity_id == r.id, AuditLog.summary.contains(mark)).limit(1))
        if done is not None:
            continue
        r.contract_status = "expired"
        audit(db, "system (umowy)", AUTO_EXPIRE_ACTION, f"Umowa „{r.name}”: status wygasła, minęła {mark}",
              company_id=r.company_id, entity="recurring", entity_id=r.id)
        touched.add(r.id)
    if touched:
        db.commit()
    return len(touched)  # liczba zmienionych umow


def _end_invoicing(db: Session, r: RecurringInvoice) -> None:
    """Kolejny termin wypada po dacie konca: umowa konczy fakturowanie, z wpisem w historii."""
    r.active = False
    audit(db, "system (umowy)", "recurring.auto_end",
          f"Umowa „{r.name}”: koniec faktur, termin {r.next_date:%d.%m.%Y} jest po dacie końca {r.end_date:%d.%m.%Y}",
          company_id=r.company_id, entity="recurring", entity_id=r.id)


def generate(db: Session, actor: str, r: RecurringInvoice, advance: bool = True) -> Invoice:
    """Tworzy fakture za termin r.next_date. advance=True przesuwa harmonogram na kolejny termin."""
    when = r.next_date
    buyer = {"contractor_id": r.contractor_id} if r.contractor_id else \
        {"name": r.buyer_name, "nip": r.buyer_nip, "address": r.buyer_address, "country": r.buyer_country}
    rows = []
    for it in items(r):
        row = dict(it, name=fill(it["name"], when))
        if not row.get("product_id"):
            row.pop("product_id", None)
        rows.append(row)
    from . import bank_accounts
    acc = bank_accounts.own(db, r.company_id, r.bank_account_id) if r.bank_account_id else None
    inv = create_invoice_draft(db, actor, dict(
        company=r.company_id, kind="vat", buyer=buyer, items=rows, prices_gross=r.prices_gross,
        payment_method=r.payment_method, due_days=r.due_days, issue_date=max(when, clock.today_local()).isoformat(),
        sale_date=when.isoformat(), notes=invoice_notes(r, when),
        **({"bank_account_id": acc.id} if acc is not None else {})))
    inv.recurring_id = r.id
    inv.brand_id = r.brand_id
    recipient.copy(r, inv)  # odbiorca (np. szkola przy fakturze dla powiatu) z umowy
    db.commit()
    if r.mode in ("issue", "send"):
        inv = issue_invoice(db, actor, inv.id, auto_ksef=False)  # KSeF nizej, z zapisem bledu
    # Harmonogram przesuwamy od razu po utworzeniu faktury: blad KSeF albo maila nie moze sprawic,
    # ze za godzine powstanie druga faktura za ten sam termin.
    if advance:
        r.next_date = add_months(when, r.interval_months, r.day_of_month)
        if r.end_date and r.next_date > r.end_date:
            r.active = False
    r.last_error = ""
    db.commit()
    errors = []
    if r.mode in ("issue", "send"):
        errors += _ksef(db, actor, inv)
    if r.mode == "send":
        if errors:
            errors.append("mail do klienta nie poszedł, bo faktury nie ma w KSeF; wyślij ją ręcznie po wysyłce do KSeF")
        else:
            try:
                _send(db, actor, r, inv)
                db.commit()
            except Exception as e:  # noqa: BLE001
                db.rollback()
                errors.append(f"mail: {e}")
    if errors:
        r = db.get(RecurringInvoice, r.id)
        r.last_error = (f"{inv.number}: " + "; ".join(errors))[:1000]
        db.commit()
        log.warning("Faktura cykliczna %s: %s", r.name, r.last_error)
    return inv


def _ksef(db: Session, actor: str, inv: Invoice) -> list[str]:
    """Wystawiona faktura cykliczna idzie do KSeF tak jak przy wystawieniu recznym: gdy firma ma wlaczony KSeF,
    a kontrahent ma zaznaczone "wysylaj faktury do KSeF automatycznie". Bez ptaszka wlasciciel wysyla recznie."""
    from .ksef import service as ksef

    c = inv.contractor
    if c is None or not c.ksef_auto or not ksef.enabled(inv.company) or not ksef.can_send(inv):
        return []
    try:
        ksef.send(db, actor, inv.id)
    except Exception as e:  # noqa: BLE001
        db.rollback()
        return [f"KSeF: {e}"]
    return []


def _html_body(tpl: EmailTemplate, ctx: dict, pay_url: str, body: str = "") -> str:
    """Tresc HTML maila: szablon z grafika albo (gdy jest link do platnosci) tekst z przyciskiem "Zaplac online"."""
    from .online_pay import service as online_pay
    if not tpl.body_html:
        return online_pay.text_to_html_with_button(body, pay_url) if pay_url and pay_url in body else ""
    return online_pay.insert_into_html(mail_templates.render_html(tpl.body_html, ctx), pay_url)


def _send(db: Session, actor: str, r: RecurringInvoice, inv: Invoice) -> None:
    from .mail import service as mail

    acc = r.mail_account if r.mail_account and r.mail_account.active else None
    acc = acc or db.scalar(select(MailAccount).where(MailAccount.company_id == r.company_id, MailAccount.active)
                           .order_by(MailAccount.id).limit(1))
    if acc is None:
        raise ServiceError("Faktura wystawiona, ale nie wysłana: firma nie ma skrzynki pocztowej (Ustawienia → Poczta).")
    tpl = db.get(EmailTemplate, r.template_id) if r.template_id else None
    if tpl is not None and (tpl.company_id != r.company_id or tpl.account_id not in (None, acc.id)):
        tpl = None  # szablon innej skrzynki (innej marki) nie idzie z tej skrzynki
    tpl = (tpl or mail_templates.default_for(db, r.company, "recurring", acc.id)
           or mail_templates.default_for(db, r.company, "invoice", acc.id))
    ctx = mail_templates.with_account(mail_templates.context(r.company, inv), r.company, acc)
    mail_templates.with_footer(ctx, tpl.footer)
    ctx.update(period_ctx(inv.issue_date or clock.today_local()))
    from . import config
    from .online_pay import service as online_pay
    pay_url = online_pay.link_for_mail(db, r.company, config.PUBLIC_URL, invoice=inv) if config.PUBLIC_URL else ""
    ctx["link_platnosci"] = pay_url
    body = mail_templates.render(tpl.body, ctx)
    if "{link_platnosci}" not in (tpl.body or ""):
        body = online_pay.insert_into_body(body, pay_url)
    name = (inv.number or f"faktura-{inv.id}").replace("/", "-") + ".pdf"
    mail.send(db, acc, r.email_to, mail_templates.render_subject(tpl.subject, ctx), body,
              attachments=[(name, "application/pdf", pdf.render_invoice(inv))], invoice_id=inv.id,
              brand=inv.brand or tpl.brand,
              body_html=_html_body(tpl, ctx, pay_url, body))
    audit(db, actor, "mail.send", f"Faktura cykliczna {inv.number} wysłana do {r.email_to}",
          company_id=r.company_id, entity="invoice", entity_id=inv.id)


def run_due(db: Session, today: dt.date | None = None, actor: str = "system (faktury cykliczne)") -> int:
    """Tworzy zalegle faktury (za kazdy termin <= dzis). Zwraca liczbe utworzonych."""
    today = today or clock.today_local()
    made = 0
    for r in db.scalars(select(RecurringInvoice).where(RecurringInvoice.active, RecurringInvoice.invoicing,
                                                       RecurringInvoice.next_date <= today)
                        .order_by(RecurringInvoice.id)).all():
        for _ in range(24):  # zabezpieczenie: najwyzej 2 lata zaleglosci naraz
            if not r.active or r.next_date > today:
                break
            if r.end_date and r.next_date > r.end_date:
                # termin po dacie konca (np. umowa z importu): bez faktury, umowa konczy fakturowanie
                _end_invoicing(db, r)
                db.commit()
                break
            try:
                generate(db, actor, r)
                made += 1
            except Exception as e:  # noqa: BLE001
                db.rollback()
                r = db.get(RecurringInvoice, r.id)
                r.last_error = str(e)[:1000]
                db.commit()
                log.warning("Faktura cykliczna %s: %s", r.name, e)
                break
    return made


def from_invoice(inv: Invoice) -> RecurringInvoice:
    rows = [dict(name=i.name, quantity=str(i.quantity), unit=i.unit, unit_price=str(i.unit_price), vat_rate=i.vat_rate,
                 product_id=i.product_id) for i in inv.after_items]
    due = (inv.due_date - inv.issue_date).days if inv.due_date else 14
    start = add_months(inv.issue_date, 1, inv.issue_date.day)
    contractor: Contractor | None = inv.contractor
    r = RecurringInvoice(
        company_id=inv.company_id, name=f"{inv.buyer_name} – co miesiąc", contractor_id=inv.contractor_id,
        buyer_name=inv.buyer_name, buyer_nip=inv.buyer_nip, buyer_address=inv.buyer_address,
        buyer_country=inv.buyer_country or "PL",
        items_json=json.dumps(rows, ensure_ascii=False), prices_gross=inv.prices_gross, payment_method=inv.payment_method,
        due_days=max(0, due), interval_months=1, day_of_month=min(inv.issue_date.day, 28), next_date=start,
        mode="draft", email_to=(contractor.invoice_to if contractor else ""),
        notes="", active=True, last_error="", invoicing=True, number="", contract_notes="", start_date=start)
    recipient.copy(inv, r)
    return r
