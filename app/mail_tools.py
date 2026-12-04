"""Poczta dla Claude (MCP): skrzynki firmy podlaczone w Sygnavo, wyszukiwanie, odczyt i wysylka.

Wysylka idzie przez te same skrzynki co w programie, wiec mail laduje w historii kontrahenta i faktury.
Wysylka wymaga uprawnienia "issue" (jak wystawienie faktury) i potwierdzenia uzytkownika w rozmowie.
"""
from __future__ import annotations

import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import pdf, search
from . import services as svc
from .mail import service as mail
from .mail.service import MailError
from .models import Invoice, MailAccount, MailMessage, mail_visible

MAX_BODY = 20000


def _accounts(db: Session, company) -> list[MailAccount]:
    c = svc.resolve_company(db, company)
    return list(db.scalars(select(MailAccount).where(MailAccount.company_id == c.id, MailAccount.active.is_(True))
                           .order_by(MailAccount.id)))


def list_mailboxes(db: Session, company) -> list[dict]:
    return [{"id": a.id, "email": a.email, "name": a.display_name, "last_sync": a.last_sync.isoformat() if a.last_sync else None,
             "error": a.last_error or None} for a in _accounts(db, company)]


def _msg_dict(m: MailMessage, full: bool = False) -> dict:
    d = {"id": m.id, "mailbox": m.account.email, "direction": m.direction, "date": m.date.isoformat() if m.date else None,
         "from": f"{m.from_name} <{m.from_addr}>".strip() if m.from_name else m.from_addr, "to": m.to_addrs,
         "cc": m.cc_addrs, "subject": m.subject, "contractor_id": m.contractor_id, "invoice_id": m.invoice_id}
    text = m.body_text or mail.html_to_text(m.body_html or "")
    if full:
        d["body"] = text[:MAX_BODY] + ("\n[...skrócono]" if len(text) > MAX_BODY else "")
        d["message_id"] = m.message_id
    else:
        d["snippet"] = " ".join(text.split())[:200]
    return d


def search_mails(db: Session, company, query: str = "", contractor_id: int | None = None, limit: int = 20) -> list[dict]:
    # Szukamy tez w nieaktywnych skrzynkach (np. archiwum historii z Firmao); wysylka nadal tylko z aktywnych.
    c = svc.resolve_company(db, company)
    ids = list(db.scalars(select(MailAccount.id).where(MailAccount.company_id == c.id)))
    if not ids:
        return []
    q = select(MailMessage).where(MailMessage.account_id.in_(ids), mail_visible())
    if contractor_id:
        q = q.where(MailMessage.contractor_id == int(contractor_id))
    if (query or "").strip():
        q = q.where(search.match(query, MailMessage.subject, MailMessage.from_addr, MailMessage.from_name,
                                 MailMessage.to_addrs))
    q = q.order_by(MailMessage.date.desc().nulls_last(), MailMessage.id.desc()).limit(max(1, min(int(limit or 20), 100)))
    return [_msg_dict(m) for m in db.scalars(q)]


def get_mail(db: Session, mail_id: int) -> dict:
    m = db.get(MailMessage, int(mail_id))
    # MailAccount jest filtrowany po firmach organizacji (app/tenancy.py): cudza skrzynka = brak.
    acc = db.get(MailAccount, m.account_id) if m is not None else None
    if m is None or acc is None:
        raise svc.ServiceError(f"Nie ma maila o id {mail_id}.")
    return _msg_dict(m, full=True)


IMAGE_TYPES = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "gif": "image/gif", "webp": "image/webp"}


def inline_images(body: str, body_html: str, images: list) -> tuple[str, str]:
    """Obrazki w tresci maila (np. zrzut ekranu w odpowiedzi klientowi): kazdy {name, content_base64[, content_type]}
    trafia w miejsce znacznika [obraz: name] w tresci (albo na koniec, gdy znacznika nie ma). Wysylka zamienia je na
    czesci maila cid: (mail.embed_images), tak jak przy wklejeniu zrzutu w edytorze."""
    import base64
    import binascii
    import html as _h
    import re
    from . import mail_templates
    if not images:
        return body, body_html
    if not isinstance(images, list) or len(images) > 20:
        raise svc.ServiceError("images: lista najwyżej 20 obrazków.")
    if not (body_html or "").strip():
        body_html = mail_templates.text_to_html(body or "")
    for im in images:
        name = str((im or {}).get("name") or "").strip()
        if not name:
            raise svc.ServiceError("Każdy obrazek potrzebuje nazwy (name).")
        ctype = (im.get("content_type") or IMAGE_TYPES.get(name.rsplit(".", 1)[-1].lower(), "")).lower()
        if ctype not in IMAGE_TYPES.values():
            raise svc.ServiceError(f"{name}: obrazek musi być PNG, JPEG, GIF albo WEBP.")
        raw = re.sub(r"\s+", "", str(im.get("content_base64") or ""))
        try:
            size = len(base64.b64decode(raw, validate=True))
        except (binascii.Error, ValueError):
            raise svc.ServiceError(f"{name}: content_base64 nie jest poprawnym base64.") from None
        if not size:
            raise svc.ServiceError(f"{name}: pusty obrazek.")
        tag = (f'<img src="data:{ctype};base64,{raw}" alt="{_h.escape(name.rsplit(".", 1)[0], quote=True)}" '
               'style="max-width:100%;height:auto">')
        mark = re.compile(r"\[obraz:\s*" + re.escape(name) + r"\s*\]", re.I)
        if mark.search(body_html):
            body_html = mark.sub(lambda _m: tag, body_html)
        else:
            body_html += "<div><br></div><div>" + tag + "</div>"
        body = mark.sub("", body or "")
    return body, body_html


# Puste linie w tresci szablonu: tu w edytorze wpisuje sie tresc odpowiedzi (np. miedzy "Dzien dobry," a "Pozdrawiam").
_GAP = re.compile(r"(?:\s*(?:<br\s*/?>|<(div|p)[^>]*>(?:\s|&nbsp;|<br\s*/?>)*</(?:div|p)>)){2,}", re.I)


def _default_template(db: Session, acc: MailAccount):
    """Domyslny szablon ogolny skrzynki (jak przy Odpowiedz w Poczcie): najpierw przypisany do skrzynki, potem wspolny."""
    from .models import EmailTemplate
    rows = list(db.scalars(select(EmailTemplate).where(EmailTemplate.company_id == acc.company_id,
                                                       EmailTemplate.kind == "general",
                                                       EmailTemplate.is_default.is_(True))))
    return next((t for t in rows if t.account_id == acc.id), None) or next((t for t in rows if t.account_id is None), None)


def apply_template(db: Session, acc: MailAccount, body: str, body_html: str) -> str:
    """Tresc w domyslnym szablonie skrzynki: powitanie, logo i stopka marki z szablonu, a tresc w miejscu pustych linii
    (tam, gdzie w edytorze stoi kursor). Bez pustych linii tresc idzie po pierwszym akapicie."""
    from . import mail_templates
    from .models import Company
    tpl = _default_template(db, acc)
    if tpl is None:
        raise svc.ServiceError(f"Skrzynka {acc.email} nie ma domyślnego szablonu ogólnego (Poczta → Szablony).")
    company = db.get(Company, acc.company_id)
    ctx = mail_templates.with_account(mail_templates.context(company), company, acc)
    mail_templates.with_footer(ctx, tpl.footer)
    frame = mail_templates.render_html(mail_templates.body_html(tpl), ctx)
    content = body_html if (body_html or "").strip() else mail_templates.text_to_html(body or "")
    block = "<div><br></div><div>" + content + "</div><div><br></div>"
    m = _GAP.search(frame)
    if m:
        return frame[:m.start()] + block + frame[m.end():]
    m = re.search(r"<br\s*/?>|</(?:div|p)>", frame, re.I)
    return frame[:m.end()] + block + frame[m.end():] if m else block + frame


def _preview_logo(db: Session, acc: MailAccount, body_html: str) -> str:
    """W podgladzie logo marki skrzynki w miejscu [logo firmy], tak jak w wyslanym mailu (tam jako czesc cid:)."""
    import base64
    import html as _h
    from . import brands
    from .mail_templates import LOGO_MARK
    from .models import Company
    mark = _h.escape(LOGO_MARK)
    if mark not in (body_html or "") and LOGO_MARK not in (body_html or ""):
        return body_html
    company = db.get(Company, acc.company_id) if acc.company_id else None
    data, ctype = brands.logo(company, acc.brand)
    if data:
        img = (f'<img src="data:{ctype or "image/png"};base64,{base64.b64encode(data).decode()}" '
               f'alt="{_h.escape(brands.alt(company, acc.brand))}" style="max-height:56px;max-width:220px;border:0">')
    else:
        img = ""  # bez logo wysylka tez usuwa znacznik
    return body_html.replace(mark, img).replace(LOGO_MARK, img)


def send_email(db: Session, actor: str, data: dict) -> dict:
    accounts = _accounts(db, data.get("company"))
    if not accounts:
        raise svc.ServiceError("Ta firma nie ma podłączonej skrzynki. Dodaj ją w Ustawieniach → Skrzynki pocztowe.")
    want = (data.get("mailbox") or "").strip().lower()
    acc = next((a for a in accounts if a.email.lower() == want), None) if want else accounts[0]
    if acc is None:
        raise svc.ServiceError("Nie ma takiej skrzynki w tej firmie: " + ", ".join(a.email for a in accounts))
    files, invoice_id = [], None
    if data.get("invoice_id"):
        inv = db.get(Invoice, int(data["invoice_id"]))
        if inv is None or inv.company_id != acc.company_id:
            raise svc.ServiceError("Nie ma takiej faktury w tej firmie.")
        if inv.status != "issued":
            raise svc.ServiceError("Wysyłać można tylko wystawioną fakturę, nie szkic.")
        invoice_id = inv.id
        if data.get("attach_pdf", True):
            from .online_pay import service as online_pay
            online_pay.ensure_pdf_link(db, inv)
            files.append((f"{inv.number.replace('/', '_')}.pdf", "application/pdf", pdf.render_invoice(inv)))
    body, body_html = data.get("body", ""), data.get("body_html", "")
    if data.get("template"):
        body_html, body = apply_template(db, acc, body, body_html), ""
    body, body_html = inline_images(body, body_html, data.get("images") or [])
    if data.get("dry_run"):
        # Podglad do akceptacji: nic nie wychodzi i nic nie zapisuje sie w historii.
        preview = _preview_logo(db, acc, body_html)
        db.rollback()
        return {"sent": False, "dry_run": True, "from": acc.email, "to": data.get("to"),
                "subject": data.get("subject", ""), "body_html": preview, "body": body}
    try:
        msg = mail.send(db, acc, data.get("to", ""), data.get("subject", ""), body,
                        cc=data.get("cc", ""), attachments=files, in_reply_to=data.get("in_reply_to", ""),
                        invoice_id=invoice_id, body_html=body_html)
    except MailError as e:
        db.rollback()
        raise svc.ServiceError(str(e)) from None
    svc.audit(db, actor, "mail.send", f"Mail z {acc.email} do {data.get('to', '')}: {data.get('subject', '')}",
              company_id=acc.company_id, entity="invoice" if invoice_id else "", entity_id=invoice_id)
    db.commit()
    return {"sent": True, "from": acc.email, "to": data.get("to"), "mail_id": msg.id if msg is not None else None}
