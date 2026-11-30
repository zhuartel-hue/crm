"""Lista adresow na dokumentach, ktorych nie da sie pewnie rozdzielic na ulice, kod i miasto.

Tylko odczyt. Uruchomienie w kontenerze aplikacji:  python -m app.address_report
Wypisuje: rodzaj; firma; numer/id; nabywca; adres (w jednej linii). Bez zmian w bazie.
"""
from sqlalchemy import select

from app import address
from app.db import SessionLocal
from app.models import Delivery, Invoice, Offer, Order, RecurringInvoice


def main() -> None:
    sources = [
        ("faktura", Invoice, "buyer_name", "buyer_address"),
        ("cykliczna", RecurringInvoice, "buyer_name", "buyer_address"),
        ("wz/pz", Delivery, "recipient_name", "recipient_address"),
        ("zamowienie", Order, "recipient_name", "recipient_address"),
        ("oferta", Offer, "recipient_name", "recipient_address"),
    ]
    total = bad = 0
    with SessionLocal() as db:
        for kind, model, name_attr, addr_attr in sources:
            for row in db.scalars(select(model)):
                text = getattr(row, addr_attr) or ""
                if not text.strip():
                    continue
                total += 1
                if address.split(text)[3]:
                    continue
                bad += 1
                num = getattr(row, "display_number", None) or getattr(row, "number", None) or row.id
                print(f"{kind}; firma {row.company_id}; {num}; {getattr(row, name_attr)}; {text.replace(chr(10), ' | ')}")
    print(f"RAZEM: {total} adresow, do sprawdzenia {bad}")


if __name__ == "__main__":
    main()
