"""PDF faktury (WeasyPrint, szablon HTML)."""
from __future__ import annotations

import base64
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from . import calc, clock, countries

HERE = Path(__file__).parent
_env = Environment(loader=FileSystemLoader(HERE / "templates"), autoescape=select_autoescape())
_env.filters["money"] = calc.format_money
_env.filters["qty"] = calc.format_qty
_env.filters["plnwords"] = calc.amount_in_words
_env.filters["date"] = lambda d: d.strftime("%d.%m.%Y") if d else ""
_env.filters["lokalnie"] = clock.to_local
_env.filters["rate"] = calc.rate_label
_env.globals["country_name"] = countries.name


def logo_uri(company, brand=None) -> str:
    """Logo jako data: URI; marka dokumentu (gdy ma logo) ma pierwszenstwo przed logo firmy."""
    from . import brands

    data, ctype = brands.logo(company, brand)
    if not data:
        return ""
    return f"data:{ctype};base64,{base64.b64encode(data).decode()}"


def render_invoice_html(invoice, template: str | None = None) -> str:
    from .ksef import qr, service as ksef_service

    from . import payment_qr
    from .online_pay import service as online_pay

    url = ksef_service.qr_url(invoice)
    transfer = payment_qr.transfer_string(invoice)
    pay_url = online_pay.pdf_pay_url(invoice)
    return _env.get_template("invoice_pdf.html").render(
        inv=invoice, summary=calc.invoice_summary(invoice), ksef_url=url, ksef_qr=qr.svg(url) if url else "",
        transfer_qr=payment_qr.svg(transfer) if transfer else "", pay_url=pay_url,
        pay_qr=payment_qr.url_svg(pay_url) if pay_url else "",
        tpl=template or invoice.company.invoice_template or "klasyczny", logo_uri=logo_uri(invoice.company, invoice.brand),
    )


def render_invoice(invoice, template: str | None = None) -> bytes:
    from weasyprint import HTML  # import tutaj: ciezka biblioteka, nie potrzebna przy starcie

    return HTML(string=render_invoice_html(invoice, template), base_url=str(HERE)).write_pdf()


def prepare_logo(data: bytes) -> tuple[bytes, str]:
    """Logo do faktury: przyciete z bialego tla, max 1200 px szerokosci, PNG."""
    import io

    from PIL import Image, ImageChops

    try:
        im = Image.open(io.BytesIO(data))
        im.load()
    except Exception:
        raise ValueError("To nie jest obrazek (PNG albo JPG).")
    im = im.convert("RGBA")
    flat = Image.new("RGB", im.size, (255, 255, 255))
    flat.paste(im, mask=im.split()[3])
    mask = ImageChops.difference(flat, Image.new("RGB", im.size, (255, 255, 255))).convert("L").point(
        lambda p: 255 if p > 40 else 0)
    box = mask.getbbox()
    if box:
        pad = max(4, (box[3] - box[1]) // 20)
        box = (max(0, box[0] - pad), max(0, box[1] - pad), min(im.width, box[2] + pad), min(im.height, box[3] + pad))
        flat = flat.crop(box)
    if flat.width > 1200:
        flat = flat.resize((1200, round(flat.height * 1200 / flat.width)))
    out = io.BytesIO()
    flat.save(out, "PNG", optimize=True)
    return out.getvalue(), "image/png"
