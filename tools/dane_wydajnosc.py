"""Sztuczne dane w skali produkcji (jak Margot + ARI po imporcie z Firmao) do pomiaru szybkosci stron.

Uzycie (TYLKO na pustej bazie testowej, nigdy na produkcji):
    DATABASE_URL=postgresql+psycopg://...  python tools/dane_wydajnosc.py

Tworzy: 772 kontrahentow, 400 produktow, 5482 faktury (z pozycjami i wplatami), 1500 WZ, 2500 kosztow,
300 zamowien, 400 ofert. Dane sa wymyslone, bez danych osobowych.
"""
from __future__ import annotations

import datetime as dt
import os
import random
import sys
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("SECRET_KEY", "dane-wydajnosc")

SKALA = float(os.environ.get("DANE_SKALA", "1"))  # np. 0.01 = maly zestaw do testow w przegladarce
N_CONTRACTORS, N_PRODUCTS, N_INVOICES, N_WZ, N_COSTS, N_ORDERS, N_OFFERS = (
    max(3, int(n * SKALA)) for n in (772, 400, 5482, 1500, 2500, 300, 400))


def main() -> None:
    from sqlalchemy import func, select

    from app import migrate
    from app.db import SessionLocal
    from app.models import (Company, Contractor, Delivery, DeliveryItem, Invoice, InvoiceItem, InvoicePayment,
                            Offer, OfferItem, Order, OrderItem, Product, PurchaseInvoice, RecurringInvoice, Task, Contact,
                            Equipment, PhoneCall)
    from app.seed import seed
    from app import users

    rnd = random.Random(42)
    migrate.upgrade()
    with SessionLocal() as db:
        seed(db)
        users.ensure_default_org(db)
        if db.scalar(select(func.count(Invoice.id))) > 0:
            sys.exit("Baza nie jest pusta, przerywam.")
        companies = db.scalars(select(Company).order_by(Company.id)).all()
        start = dt.date(2023, 1, 1)
        span = (dt.date(2026, 11, 28) - start).days
        for ci, company in enumerate(companies):
            share = 0.65 if ci == 0 else 0.35
            contractors = []
            for i in range(int(N_CONTRACTORS * share)):
                c = Contractor(company_id=company.id, name=f"Klient {ci}-{i} Sp. z o.o." if i % 3 else f"Jan Testowy {ci}-{i}",
                               is_company=bool(i % 3), nip=f"{rnd.randrange(10**9, 10**10)}" if i % 3 else "",
                               street=f"ul. Testowa {i}", postal_code="00-001", city="Miasto", email=f"k{ci}{i}@example.com",
                               phone="500000000")
                db.add(c)
                contractors.append(c)
            products = []
            for i in range(int(N_PRODUCTS * share)):
                p = Product(company_id=company.id, code=f"P{ci}-{i:04d}", name=f"Produkt testowy {i}", unit="szt.",
                            price_net=Decimal(rnd.randrange(10, 5000)), vat_rate="23", stock=Decimal(rnd.randrange(0, 50)))
                db.add(p)
                products.append(p)
            db.flush()
            for i in range(int(N_INVOICES * share)):
                d = start + dt.timedelta(days=rnd.randrange(span))
                buyer = rnd.choice(contractors)
                kind = rnd.choices(["vat", "proforma", "advance", "correction"], [90, 5, 3, 2])[0]
                inv = Invoice(company_id=company.id, kind=kind, status="issued", number=f"FV {i + 1}/{d.month:02d}/{d.year}",
                              seq=i + 1, issue_date=d, sale_date=d, due_date=d + dt.timedelta(days=14),
                              payment_method="transfer", contractor_id=buyer.id, buyer_name=buyer.name, buyer_nip=buyer.nip,
                              buyer_address=f"{buyer.street}, {buyer.postal_code} {buyer.city}",
                              ksef_status=rnd.choice(["", "accepted", "accepted", "draft"]))
                net = Decimal("0")
                for pos in range(rnd.randrange(1, 5)):
                    pr = rnd.choice(products)
                    q = Decimal(rnd.randrange(1, 5))
                    n = (pr.price_net * q).quantize(Decimal("0.01"))
                    inv.items.append(InvoiceItem(position=pos + 1, name=pr.name, quantity=q, unit="szt.", unit_price=pr.price_net,
                                                 vat_rate="23", net=n, vat=(n * Decimal("0.23")).quantize(Decimal("0.01")),
                                                 gross=(n * Decimal("1.23")).quantize(Decimal("0.01")), product_id=pr.id))
                    net += n
                inv.total_net, inv.total_vat = net, (net * Decimal("0.23")).quantize(Decimal("0.01"))
                inv.total_gross = inv.total_net + inv.total_vat
                if rnd.random() < 0.8:
                    inv.paid = inv.total_gross
                    inv.payments.append(InvoicePayment(date=d + dt.timedelta(days=5), amount=inv.total_gross, method="transfer"))
                else:
                    inv.paid = Decimal("0")
                db.add(inv)
                if i % 500 == 0:
                    db.flush()
            for i in range(int(N_WZ * share)):
                d = start + dt.timedelta(days=rnd.randrange(span))
                buyer = rnd.choice(contractors)
                w = Delivery(company_id=company.id, status="issued", number=f"WZ {i + 1}/{d.year}", seq=i + 1, issue_date=d,
                             contractor_id=buyer.id, recipient_name=buyer.name, recipient_address=buyer.city)
                for pos in range(rnd.randrange(1, 4)):
                    pr = rnd.choice(products)
                    w.items.append(DeliveryItem(position=pos + 1, product_id=pr.id, code=pr.code, name=pr.name,
                                                quantity=Decimal(1), unit="szt.", unit_price=pr.price_net, vat_rate="23"))
                db.add(w)
            for i in range(int(N_COSTS * share)):
                d = start + dt.timedelta(days=rnd.randrange(span))
                g = Decimal(rnd.randrange(20, 20000))
                db.add(PurchaseInvoice(company_id=company.id, ksef_env="prod", ksef_number=f"KSEF-{ci}-{i}",
                                       invoice_number=f"K/{i}/{d.year}", issue_date=d, seller_nip="1234567890",
                                       seller_name=f"Dostawca {i % 120}", net=(g / Decimal("1.23")).quantize(Decimal("0.01")),
                                       vat=g - (g / Decimal("1.23")).quantize(Decimal("0.01")), gross=g, currency="PLN",
                                       due_date=d + dt.timedelta(days=14), status=rnd.choice(["new", "paid", "paid"]),
                                       verified_at=dt.datetime.combine(d, dt.time(12)) if rnd.random() < 0.7 else None))
            for i in range(int(N_ORDERS * share)):
                d = start + dt.timedelta(days=rnd.randrange(span))
                buyer = rnd.choice(contractors)
                # co drugie jak z Allegro: numer z kanalem i statusem platnosci (najszersza kolumna Numer)
                o = Order(company_id=company.id, status="ready" if i % 2 else "new", number=f"ZAM {i + 1}/{d.year}",
                          seq=i + 1, issue_date=d, contractor_id=buyer.id, recipient_name=buyer.name,
                          title=f"Zamowienie {i}", channel="allegro" if i % 2 == 0 else "",
                          payment_status="partial" if i % 2 == 0 else "")
                pr = rnd.choice(products)
                o.items.append(OrderItem(position=1, product_id=pr.id, name=pr.name, quantity=Decimal(1), unit="szt.",
                                         unit_price=pr.price_net, vat_rate="23"))
                db.add(o)
            for i in range(int(N_OFFERS * share)):
                d = start + dt.timedelta(days=rnd.randrange(span))
                buyer = rnd.choice(contractors)
                of = Offer(company_id=company.id, number=f"OF {i + 1}/{d.year}", seq=i + 1, issue_date=d,
                           contractor_id=buyer.id, recipient_name=buyer.name, title=f"Oferta {i}")
                pr = rnd.choice(products)
                of.items.append(OfferItem(position=1, product_id=pr.id, name=pr.name, quantity=Decimal(1), unit="szt.",
                                          unit_price=pr.price_net, vat_rate="23"))
                db.add(of)
            # pozostale listy (umowy, zadania, kontakty, sprzet, polaczenia), zeby test szerokosci widzial kazda tabele
            for i in range(max(3, int(60 * SKALA))):
                buyer = rnd.choice(contractors)
                d = start + dt.timedelta(days=rnd.randrange(span))
                db.add(RecurringInvoice(company_id=company.id, name=f"Abonament monitoring {i}", contractor_id=buyer.id,
                                        buyer_name=buyer.name, buyer_nip=buyer.nip, number=f"UM/{i + 1}/{d.year}",
                                        next_date=dt.date(2026, 12, 1), signed_date=d, start_date=d, email_to=buyer.email,
                                        items_json='[{"name": "Abonament", "quantity": "1", "unit": "szt.", '
                                                   '"unit_price": "123.00", "vat_rate": "23"}]'))
                db.add(Task(company_id=company.id, title=f"Serwis instalacji {i}", contractor_id=buyer.id,
                            due_at=dt.datetime.combine(d, dt.time(10))))
                db.add(Contact(company_id=company.id, contractor_id=buyer.id, first_name="Osoba", last_name=f"Testowa {i}",
                               position="Kierownik", email=f"o{ci}{i}@example.com", phone="500000000"))
                db.add(Equipment(company_id=company.id, name=f"Kamera testowa {i}", contractor_id=buyer.id,
                                 install_date=d))
                db.add(PhoneCall(company_id=company.id, started_at=dt.datetime.combine(d, dt.time(9)), seconds=60 + i,
                                 phone="500000000", contractor_id=buyer.id))
            db.commit()
        print("Gotowe:", {m.__tablename__: db.scalar(select(func.count(m.id))) for m in
                          (Contractor, Product, Invoice, InvoiceItem, Delivery, PurchaseInvoice, Order, Offer)})


if __name__ == "__main__":
    main()
