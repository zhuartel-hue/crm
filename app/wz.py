"""Dokumenty magazynowe: WZ (wydanie towaru odbiorcy, z podpisem na telefonie) i PZ (przyjecie od dostawcy).

Pozycje moga miec ceny i VAT (jak w Firmao: towar, dojazd w km, roboczogodziny), z WZ mozna wystawic fakture.
Wystawienie dokumentu zmienia stan magazynowy produktow (WZ minus, PZ plus), uslug nie liczy.
"""
from __future__ import annotations

import base64
import datetime as dt
import io
from decimal import Decimal
from zoneinfo import ZoneInfo

from PIL import Image
from sqlalchemy.orm import Session

from . import clock
from . import calc, numbering
from .models import DELIVERY_KINDS, VAT_RATES, Delivery, DeliveryItem, Invoice, Product, StockMovement

MAX_SIGNATURE = 2 * 1024 * 1024


def from_invoice(inv: Invoice) -> Delivery:
    d = Delivery(company_id=inv.company_id, kind="wz", status="draft", issue_date=clock.today_local(),
                 contractor_id=inv.contractor_id, recipient_name=inv.buyer_name, recipient_address=inv.buyer_address,
                 recipient_country=inv.buyer_country or "PL",
                 invoice_id=inv.id, notes="", signed_by="", prices_gross=inv.prices_gross,
                 brand_id=inv.brand_id)  # ta sama marka (logo) co faktura
    for i, it in enumerate(inv.after_items, start=1):
        d.items.append(DeliveryItem(position=i, product_id=it.product_id, code=it.product.code if it.product else "",
                                    name=it.name, quantity=it.quantity, unit=it.unit, unit_price=it.unit_price,
                                    vat_rate=it.vat_rate))
    recalculate(d)
    return d


def _at(values, k, default=""):
    return values[k] if values is not None and k < len(values) else default


def set_items(db: Session, d, names, qtys, units, product_ids, prices=None, rates=None, item_cls=DeliveryItem,
              require_price: bool = False) -> None:
    """Pozycje z formularza. Cena jest opcjonalna (WZ bez cen tez jest poprawna), VAT domyslnie z produktu albo 23."""
    d.items.clear()
    pos = 0
    for k, name in enumerate(names):
        name = (name or "").strip()
        if not name:
            continue
        pos += 1
        qty = calc.parse_decimal(_at(qtys, k, "1"), Decimal("1"))
        if qty is None or qty <= 0:
            raise ValueError(f"Pozycja {pos}: ilość musi być większa od zera.")
        pid = _at(product_ids, k)
        product = db.get(Product, int(pid)) if str(pid).isdigit() else None
        if product is not None and product.company_id != d.company_id:
            product = None
        if product is not None and product.label == name:
            name = product.name
        try:
            price = calc.parse_decimal(_at(prices, k), None)
        except ValueError:
            raise ValueError(f"Pozycja {pos}: niepoprawna cena.") from None
        if price is None and require_price:
            raise ValueError(f"Pozycja {pos}: podaj cenę.")
        if price is not None and price < 0:
            raise ValueError(f"Pozycja {pos}: cena nie może być ujemna.")
        rate = _at(rates, k) or (product.vat_rate if product else "23")
        if rate not in VAT_RATES:
            raise ValueError(f"Pozycja {pos}: stawka VAT jedna z {', '.join(VAT_RATES)}.")
        d.items.append(item_cls(position=pos, product_id=product.id if product else None,
                                code=product.code if product else "", name=name[:500], quantity=qty,
                                unit=(_at(units, k) or "szt.")[:10], unit_price=price, vat_rate=rate))
    recalculate(d)


def recalculate(d) -> None:
    net = vat = gross = Decimal("0")
    for it in d.items:
        if it.unit_price is None:
            it.net = it.vat = it.gross = Decimal("0")
            continue
        line = calc.vat_line(it.quantity, it.unit_price, it.vat_rate, bool(d.prices_gross))
        it.net, it.vat, it.gross = line.net, line.vat, line.gross
        net, vat, gross = net + line.net, vat + line.vat, gross + line.gross
    d.total_net, d.total_vat, d.total_gross = net, vat, gross


def has_prices(d: Delivery) -> bool:
    return any(it.unit_price is not None for it in d.items)


def issue(db: Session, d: Delivery) -> None:
    if d.status == "issued":
        return
    if d.kind not in DELIVERY_KINDS:
        raise ValueError("Nieznany rodzaj dokumentu.")
    if not d.items:
        raise ValueError(f"{d.kind_short} nie ma pozycji.")
    if not d.recipient_name.strip():
        raise ValueError("Podaj odbiorcę." if d.kind == "wz" else "Podaj dostawcę.")
    seq, number = numbering.next_number(db, d.company, d.kind, d.issue_date)
    d.seq, d.number, d.status = seq, number, "issued"
    sign_ = -1 if d.kind == "wz" else 1
    for it in d.items:
        product = it.product if it.product is not None else (db.get(Product, it.product_id) if it.product_id else None)
        if product is None or product.is_service:
            continue
        product.stock = (product.stock or Decimal("0")) + sign_ * it.quantity
        db.add(StockMovement(product_id=product.id, delivery=d, date=d.issue_date, quantity=sign_ * it.quantity,
                             note=number[:200]))


def snapshot(d: Delivery) -> dict:
    """Stan wystawionego dokumentu przed edycja: data i wplyw na magazyn wg produktu."""
    return {"date": d.issue_date, "stock": _stock_effect(None, d)}


def _stock_effect(db: Session | None, d: Delivery) -> dict[int, Decimal]:
    """Ile dokument zmienia stan kazdego produktu (WZ minus, PZ plus; uslug nie liczy)."""
    sign_ = -1 if d.kind == "wz" else 1
    out: dict[int, Decimal] = {}
    for it in d.items:
        if not it.product_id:
            continue
        product = it.product if it.product is not None and it.product.id == it.product_id else \
            (db.get(Product, it.product_id) if db is not None else None)
        if product is None or product.is_service:
            continue
        out[product.id] = out.get(product.id, Decimal("0")) + sign_ * Decimal(it.quantity)
    return out


def apply_issued_edit(db: Session, d: Delivery, before: dict) -> list[str]:
    """Po zmianie wystawionej WZ/PZ: numer zostaje, stan magazynu dostaje roznice, podpis odbiorcy zostaje.

    Zwraca liste zmian do dziennika zmian i komunikatu. Bledy (ValueError) = nic sie nie zapisuje.
    """
    from . import numbering

    if not d.items:
        raise ValueError(f"{d.kind_short} nie ma pozycji.")
    if not d.recipient_name.strip():
        raise ValueError("Podaj odbiorcę." if d.kind == "wz" else "Podaj dostawcę.")
    old_date = before["date"]
    if numbering.period_for(d.company, d.issue_date) != numbering.period_for(d.company, old_date):
        okres = "miesiącu" if d.company.numbering_reset == "month" else "roku"
        raise ValueError(f"Datę można zmienić tylko w tym samym {okres}, z którego jest numer {d.number} "
                         f"(inaczej numer nie pasowałby do daty).")
    notes = []
    db.flush()
    new_effect = _stock_effect(db, d)
    old_effect = before["stock"]
    for pid in sorted(set(old_effect) | set(new_effect)):
        diff = new_effect.get(pid, Decimal("0")) - old_effect.get(pid, Decimal("0"))
        if diff == 0:
            continue
        product = db.get(Product, pid)
        if product is None:
            continue
        product.stock = (product.stock or Decimal("0")) + diff
        db.add(StockMovement(product_id=pid, delivery=d, date=d.issue_date, quantity=diff,
                             note=f"Zmiana {d.number}"[:200]))
    if any(old_effect.get(p, 0) != new_effect.get(p, 0) for p in set(old_effect) | set(new_effect)):
        notes.append("stan magazynu poprawiony o różnicę")
    # Podpis odbiorcy zostaje takze po zmianie towaru lub ilosci (wlasciciel 2026-12-03 11:27, karta decyzji).
    return notes


def adjust_stock(db: Session, product: Product, new_stock: Decimal, note: str = "") -> None:
    """Reczna korekta stanu (inwentaryzacja): zapisuje roznice jako ruch."""
    diff = new_stock - (product.stock or Decimal("0"))
    if diff == 0:
        return
    product.stock = new_stock
    db.add(StockMovement(product_id=product.id, date=clock.today_local(), quantity=diff,
                         note=(note or "Korekta stanu")[:200]))


SUMMARY_NAME = "Sprzedaż towarów wg dokumentów WZ"


def to_invoice(db: Session, actor: str, d: Delivery, summary_name: str | None = None) -> Invoice:
    """Szkic faktury VAT z pozycji jednej WZ."""
    return to_invoice_many(db, actor, [d], summary_name)


def summary_name_from_form(form) -> str | None:
    """Tryb pozycji z formularza: None = wszystkie pozycje z WZ, tekst = jedna pozycja zbiorcza o tej nazwie."""
    if form.get("pozycje") != "zbiorcza":
        return None
    return " ".join((form.get("nazwa_zbiorcza") or "").split())[:500] or SUMMARY_NAME


def basis_note(docs: list[Delivery]) -> str:
    """Adnotacja na fakturze (widoczna na PDF i w KSeF): z jakich WZ ja wystawiono."""
    numbers = ", ".join(d.number for d in docs)
    return ("Wystawiono na podstawie dokumentu WZ: " if len(docs) == 1 else
            "Wystawiono na podstawie dokumentów WZ: ") + numbers


def _summarize(db: Session, company_id: int, items: list[dict], prices_gross: bool, name: str) -> list[dict]:
    """Wszystkie pozycje WZ jako jedna pozycja (po jednej na kazda stawke VAT, bo stawek nie wolno laczyc).

    Ceny liczone jak na zwyklej fakturze (z WZ albo z katalogu), suma wartosci w cenach netto albo brutto WZ.
    """
    from .services import _parse_items

    parsed = _parse_items(items, db=db, prices_gross=prices_gross, company_id=company_id)
    sums: dict[str, Decimal] = {}
    for it in parsed:
        line = calc.vat_line(it.quantity, it.unit_price, it.vat_rate, prices_gross)
        sums[it.vat_rate] = sums.get(it.vat_rate, Decimal("0")) + (line.gross if prices_gross else line.net)
    order = [r for r in VAT_RATES if r in sums] + [r for r in sums if r not in VAT_RATES]
    out = []
    for rate in order:
        label = name if len(order) == 1 else f"{name} – VAT {rate}{'%' if rate.isdigit() else ''}"
        out.append(dict(name=label[:500], quantity="1", unit="kpl.", unit_price=str(sums[rate]), vat_rate=rate))
    return out


def _buyer_key(d: Delivery):
    if d.contractor_id:
        return ("c", d.contractor_id)
    return ("n", " ".join(d.recipient_name.lower().split()))


def to_invoice_many(db: Session, actor: str, docs: list[Delivery], summary_name: str | None = None) -> Invoice:
    """Jeden szkic faktury VAT z kilku WZ tego samego odbiorcy i tej samej firmy.

    Ceny z WZ, a gdy brak, z katalogu produktow. Na fakturze sama nazwa pozycji (bez kodu produktu).
    summary_name: zamiast wszystkich pozycji jedna pozycja zbiorcza o tej nazwie (po jednej na stawke VAT).
    W informacjach widocznych na fakturze adnotacja z numerami WZ.
    Po utworzeniu szkicu kazda WZ wskazuje te fakture (jest „zafakturowana”); usuniecie szkicu to zwalnia.
    """
    from .services import ServiceError, create_invoice_draft

    if not docs:
        raise ValueError("Zaznacz co najmniej jedną WZ.")
    docs = sorted({d.id: d for d in docs}.values(), key=lambda d: (d.issue_date, d.id))
    for d in docs:
        if d.kind != "wz":
            raise ValueError(f"{d.display_number}: fakturę wystawia się tylko z WZ.")
        if d.status != "issued":
            raise ValueError(f"{d.display_number}: najpierw wystaw WZ.")
        if d.invoice_id:
            raise ValueError(f"{d.display_number} ma już fakturę.")
    if len({d.company_id for d in docs}) > 1:
        raise ValueError("Zaznaczone WZ są z różnych firm.")
    if len({_buyer_key(d) for d in docs}) > 1:
        raise ValueError("Zaznaczone WZ mają różnych odbiorców. Jedna faktura może objąć WZ tylko jednego kontrahenta.")
    if len({bool(d.prices_gross) for d in docs}) > 1:
        raise ValueError("Zaznaczone WZ mają ceny raz netto, raz brutto. Wystaw je osobnymi fakturami.")
    items = []
    for d in docs:
        for it in d.items:
            row = dict(name=it.name, quantity=str(it.quantity), unit=it.unit, vat_rate=it.vat_rate)
            if it.product_id:
                row["product_id"] = it.product_id
            if it.unit_price is not None:
                row["unit_price"] = str(it.unit_price)
            elif not it.product_id:
                raise ValueError(f"{d.display_number}, pozycja {it.position} ({it.name}) nie ma ceny: uzupełnij ją "
                                 "na fakturze ręcznie albo dopisz cenę w produkcie.")
            items.append(row)
    first = docs[0]
    buyer = {"contractor_id": first.contractor_id} if first.contractor_id else \
        {"name": first.recipient_name, "address": first.recipient_address, "country": first.recipient_country}
    try:
        if summary_name:
            items = _summarize(db, first.company_id, items, bool(first.prices_gross), summary_name)
        inv = create_invoice_draft(db, actor, dict(company=first.company_id, kind="vat", buyer=buyer, items=items,
                                                   prices_gross=bool(first.prices_gross),
                                                   notes=basis_note(docs)[:2000]))
    except ServiceError as e:
        raise ValueError(str(e)) from None
    if len({d.brand_id for d in docs}) == 1:  # wspolna marka WZ przechodzi na fakture; rozne = logo firmy
        inv.brand_id = first.brand_id
    for d in docs:
        d.invoice_id = inv.id
    db.commit()
    return inv


def payment_state(d: Delivery) -> str:
    """Stan zaplaty WZ wg powiazanej faktury: paid / partial / unpaid / draft (szkic faktury) / none (bez faktury)."""
    inv = d.invoice
    if inv is None:
        return "none"
    if inv.status != "issued":
        return "draft"
    if inv.to_pay <= 0:
        return "paid"
    return "partial" if (inv.paid or 0) > 0 else "unpaid"


def paid_checked(d: Delivery) -> bool:
    """Ptaszek w kolumnie "Zaplacone": reczny wybor uzytkownika, a bez niego automatycznie, gdy faktura do WZ
    jest wystawiona (wlasciciel 2026-12-03). Szkic faktury nie zaznacza."""
    if d.paid_mark is not None:
        return bool(d.paid_mark)
    return d.invoice is not None and d.invoice.status == "issued"


def paid_hint(d: Delivery) -> str:
    """Podpowiedz przy ptaszku: skad sie wzial (recznie / z faktury)."""
    if d.paid_mark is not None:
        return "Zaznaczone ręcznie" if d.paid_mark else "Odznaczone ręcznie"
    if d.invoice is not None and d.invoice.status == "issued":
        return f"Automatycznie: wystawiono fakturę {d.invoice.display_number}"
    return "Kliknij, aby zaznaczyć jako zapłacone"


def sign(d: Delivery, data_url: str, name: str) -> None:
    """Zapisuje podpis z kanwy (data:image/png;base64,...) jako PNG na bialym tle."""
    if d.status != "issued":
        raise ValueError("Najpierw wystaw WZ.")
    if not data_url.startswith("data:image/png;base64,"):
        raise ValueError("Brak podpisu.")
    raw = base64.b64decode(data_url.split(",", 1)[1], validate=False)
    if len(raw) > MAX_SIGNATURE:
        raise ValueError("Podpis jest za duży.")
    try:
        img = Image.open(io.BytesIO(raw))
        img.load()
    except Exception as e:  # noqa: BLE001
        raise ValueError("Nie można odczytać podpisu.") from e
    img = img.convert("RGBA")
    if img.getbbox() is None or img.getchannel("A").getbbox() is None:
        raise ValueError("Podpis jest pusty.")
    img.thumbnail((1200, 400))
    bg = Image.new("RGB", img.size, (255, 255, 255))
    bg.paste(img, mask=img.getchannel("A"))
    out = io.BytesIO()
    bg.save(out, "PNG", optimize=True)
    d.signature_png = out.getvalue()
    d.signed_by = (name or "").strip()[:200]
    d.signed_at = dt.datetime.now(ZoneInfo("Europe/Warsaw")).replace(tzinfo=None)


def signature_data_url(d: Delivery) -> str:
    return "data:image/png;base64," + base64.b64encode(d.signature_png).decode() if d.signature_png else ""


def render_html(d: Delivery, prices: bool = True) -> str:
    from .pdf import _env, logo_uri

    # Logo tylko z wybranej marki (bez marki WZ jest bez logo, jak dotad).
    logo = logo_uri(None, d.brand) if d.brand is not None else ""
    return _env.get_template("wz_pdf.html").render(d=d, signature=signature_data_url(d), show_prices=prices,
                                                    logo_uri=logo)


def render_pdf(d: Delivery, prices: bool = True) -> bytes:
    from weasyprint import HTML

    from .pdf import HERE

    return HTML(string=render_html(d, prices), base_url=str(HERE)).write_pdf()
