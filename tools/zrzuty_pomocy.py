"""Zrzuty ekranu dla asystenta AI (okienko Pomoc) i bazy wiedzy: robi je sam, na danych testowych.

Uruchom po kazdej zmianie wygladu (albo przed wydaniem):

    python tools/zrzuty_pomocy.py            # wszystkie zrzuty
    python tools/zrzuty_pomocy.py faktura-nowa ustawienia-logo

Co robi:
1. Startuje Sygnavo na pustej, tymczasowej bazie SQLite z firmami i klientami testowymi (zadnych prawdziwych danych).
2. W Chromium (Playwright) otwiera kazda strone z listy SCREENS, podswietla elementy do klikniecia
   ta sama funkcja co przycisk „Pokaż na ekranie” (SygPomoc.highlight z app/static/pomoc.js): czerwona ramka i numer.
3. Zapisuje PNG i opis do docs/wiedza/zrzuty/ (zrzuty.json czyta asystent).
Gdy przycisku nie ma na stronie (zmienil sie wyglad), skrypt konczy sie bledem i mowi, ktory zrzut poprawic.

Nowy zrzut: dopisz go do SCREENS (id, tytul, strona, kroki: css + opcjonalny tekst + opis dla asystenta).
"""
from __future__ import annotations

import datetime as dt
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "wiedza" / "zrzuty"
WIDTH = 1280

# id: krotki, z malych liter i myslnikow. steps: css (selektor), text (fragment napisu), label (opis dla asystenta).
SCREENS = [
    {"id": "start-pulpit", "title": "Start: sprzedaż dnia i sprawy do załatwienia", "page": "/",
     "steps": [{"css": ".st-seg a", "text": "7 dni", "label": "okres: Dziś, 7 dni albo 30 dni (liczba i wykres)"},
               {"css": ".st-alert .btn", "label": "najważniejszy alert z przyciskiem akcji"},
               {"css": ".st-queue .st-count", "label": "Czeka na Ciebie: ile spraw czeka na decyzję"},
               {"css": ".st-item.first button[data-key=ok]", "label": "Zatwierdź (albo klawisz Enter)"},
               {"css": ".st-item.first button[data-key=no]", "label": "Odrzuć (albo klawisz Esc)"}]},
    {"id": "pomoc-okienko", "title": "Przycisk Pomoc", "page": "/",
     "steps": [{"css": ".pz-btn", "label": "przycisk Pomoc (znak zapytania) w prawym dolnym rogu"}]},
    {"id": "firma-przelacznik", "title": "Przełącznik firm", "page": "/",
     "steps": [{"css": ".switch button", "label": "przełącznik firm u góry menu"}]},
    {"id": "faktura-nowa", "title": "Lista faktur: nowa faktura", "page": "/faktury",
     "steps": [{"css": "a.btn", "text": "+ Faktura", "label": "przycisk + Faktura"}]},
    {"id": "faktura-formularz", "title": "Formularz faktury", "page": "/faktury/nowa",
     "steps": [{"css": "#buyer_nip", "label": "pole NIP nabywcy"},
               {"css": "button", "text": "Pobierz po NIP", "label": "Pobierz po NIP (dane z GUS i białej listy VAT; po wpisaniu NIP-u pobierają się same)"},
               {"css": "#buyer_address_street", "label": "adres w trzech polach: ulica i numer, kod pocztowy, miejscowość"},
               {"css": "#buyer_phone", "label": "telefon nabywcy (zapisuje się na karcie kontrahenta, tak jak e-mail)"},
               {"css": "#items .item:last-of-type [name=item_name]", "label": "pusty wiersz na następną pozycję (pojawia się sam)"},
               {"css": "button[value=issue]", "label": "Wystaw fakturę (nadaje numer)"}]},
    {"id": "ustawienia-dane-firmy", "title": "Ustawienia: dane firmy na fakturze", "page": "/ustawienia",
     "steps": [{"css": "input[name=nip]", "label": "NIP firmy"},
               {"css": "button", "text": "Pobierz z GUS", "label": "Pobierz z GUS: nazwa, adres i konto z rejestrów"},
               {"css": "a[href='#konta']", "label": "konto na fakturze: zmiana albo kolejne konto w sekcji Konta bankowe"}]},
    {"id": "ustawienia-logo", "title": "Ustawienia: logo i wygląd faktury", "page": "/ustawienia",
     "steps": [{"css": "input[name=logo]", "label": "Wybierz plik z logo (PNG lub JPG)"},
               {"css": "button", "text": "Zapisz wygląd", "label": "Zapisz wygląd"}]},
    {"id": "ustawienia-ksef", "title": "Ustawienia: KSeF", "page": "/ustawienia",
     "steps": [{"css": "select[name=ksef_env] + .picker input", "label": "Środowisko KSeF (testowe albo produkcyjne)"},
               {"css": "select[name=ksef_auth] + .picker input", "label": "Logowanie: certyfikat albo token"},
               {"css": "button", "text": "Zapisz KSeF", "label": "Zapisz KSeF"}]},
    {"id": "ustawienia-poczta", "title": "Ustawienia: przejście do skrzynek pocztowych", "page": "/ustawienia",
     "steps": [{"css": "a.btn", "text": "Skrzynki pocztowe", "label": "Skrzynki pocztowe"}]},
    {"id": "poczta-skrzynka", "title": "Nowa skrzynka pocztowa", "page": "/ustawienia/poczta",
     "steps": [{"css": "input[name=email]", "label": "adres e-mail skrzynki"},
               {"css": "input[name=imap_host]", "label": "serwer IMAP (od dostawcy poczty)"},
               {"css": "button", "text": "Zapisz skrzynkę", "label": "Zapisz skrzynkę"}]},
    {"id": "uzytkownik-nowy", "title": "Dodawanie użytkownika", "page": "/ustawienia/uzytkownicy",
     "steps": [{"css": "input[name=email][type=email]", "label": "e-mail nowej osoby (to jej login)"},
               {"css": "form:has(input[type=email]) select[name=role] + .picker input", "label": "rola (co widzi w programie)"},
               {"css": "button", "text": "Dodaj", "label": "Dodaj"}]},
    {"id": "kontrahent-nowy", "title": "Kontrahenci: nowy kontrahent", "page": "/kontrahenci",
     "steps": [{"css": "a.btn", "text": "+ Kontrahent", "label": "przycisk + Kontrahent"}]},
    {"id": "kontrahent-notatki", "title": "Karta kontrahenta: notatki (wpisz i zmień w miejscu)", "page": "/kontrahenci/1#notatki",
     "steps": [{"css": ".note-pin textarea", "label": "stała notatka: kliknij i pisz, zapisuje się po wyjściu z pola"},
               {"css": "#notatki ~ form textarea[name=text]", "label": "nowa notatka (Ctrl+Enter zapisuje)"},
               {"css": ".note-edit", "label": "Edytuj (albo kliknij w treść notatki), potem Zapisz"}]},
    {"id": "kontrahent-umowa-pdf", "title": "Karta kontrahenta: podpisana umowa PDF", "page": "/kontrahenci/1#umowy",
     "steps": [{"css": "#umowa-pdf input[name=file]", "label": "wybierz plik umowy (PDF albo zdjęcie, do 25 MB)"},
               {"css": "#umowa-pdf input[name=number]", "label": "numer, data zawarcia i okres umowy (od, do)"},
               {"css": "#umowa-pdf button", "text": "Dodaj umowę", "label": "Dodaj umowę: umowa trafia też do modułu Umowy"}]},
    {"id": "kontrahent-gus", "title": "Nowy kontrahent: dane z GUS po NIP", "page": "/kontrahenci/nowy",
     "steps": [{"css": "#c_nip", "label": "wpisz NIP: nazwa, adres, REGON i KRS uzupełnią się same"},
               {"css": "button", "text": "Pobierz z GUS", "label": "Pobierz z GUS (nadpisuje pola danymi z rejestru)"}]},
    {"id": "kontrahent-biala-lista", "title": "Karta kontrahenta: status VAT i rachunki z białej listy", "page": "/kontrahenci/1",
     "steps": [{"css": "#dane-rejestry .badge", "label": "status VAT z wykazu MF i czy konto z karty jest na białej liście"},
               {"css": "#dane-rejestry button", "text": "Sprawdź teraz", "label": "Sprawdź teraz (odświeża dane z MF i GUS)"}]},
    {"id": "koszt-biala-lista", "title": "Koszt: ostrzeżenie, gdy konta nie ma na białej liście", "page": "/koszty/1",
     "steps": [{"css": ".error", "label": "ostrzeżenie: konta z faktury nie ma w wykazie sprzedawcy"},
               {"css": "button", "text": "Sprawdź na białej liście", "label": "Sprawdź na białej liście (najlepiej w dniu przelewu)"}]},
    {"id": "produkt-nowy", "title": "Produkty: nowy produkt", "page": "/produkty",
     "steps": [{"css": "a.btn", "text": "+ Produkt", "label": "przycisk + Produkt"}]},
    {"id": "oferta-nowa", "title": "Oferty: nowa oferta", "page": "/oferty",
     "steps": [{"css": "a.btn", "text": "+ Oferta", "label": "przycisk + Oferta"}]},
    {"id": "wz-faktura", "title": "Magazyn: faktura z kilku WZ", "page": "/wz",
     "steps": [{"css": "select[name=rodzaj] + .picker input", "label": "filtr: wybierz WZ bez faktury"},
               {"css": ".wz-opts label", "text": "pozycja zbiorcza", "label": "na fakturze: wszystkie pozycje z WZ albo jedna pozycja zbiorcza (nazwa do wpisania)"},
               {"css": "button", "text": "Faktura z zaznaczonych WZ", "label": "Faktura z zaznaczonych WZ"}]},
    {"id": "koszty-dodaj", "title": "Koszty: faktura kosztowa spoza KSeF", "page": "/koszty",
     "steps": [{"css": "a.btn", "text": "Dodaj koszt", "label": "Dodaj koszt"}]},
    {"id": "raport-sprzedazy", "title": "Raport sprzedaży dla księgowej", "page": "/raporty/sprzedaz",
     "steps": [{"css": "a.btn", "text": "Poprzedni miesiąc", "label": "Poprzedni miesiąc"},
               {"css": "a.btn", "text": "PDF", "label": "PDF (albo Drukuj / Excel obok)"}]},
    {"id": "bank-polaczenie", "title": "Bank: podłączenie konta", "page": "/bank",
     "steps": [{"css": "a.btn", "text": "bank", "label": "Połącz z bankiem"}]},
    {"id": "powiadomienia-wlacz", "title": "Powiadomienia: włączenie na urządzeniu i wybór", "page": "/konto/powiadomienia",
     "steps": [{"css": "#push-on", "label": "Włącz powiadomienia na tym urządzeniu (potem Zezwól w okienku)"},
               {"css": "input[type=checkbox]", "label": "zaznacz, które powiadomienia chcesz, osobno dla każdej firmy"},
               {"css": "button", "text": "Zapisz", "label": "Zapisz"}]},
]


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _demo_data() -> None:
    """Firmy i klienci testowi (fikcyjne nazwy i NIP-y)."""
    from sqlalchemy import select

    from app import features, services
    from app.db import SessionLocal
    from app.models import (Company, Contractor, ContractorNote, NipRegistry, Order, Organisation, Product,
                            PurchaseInvoice)

    with SessionLocal() as db:
        demo = [("Demo", "DEMO SPÓŁKA Z O.O.", "1234563218"), ("Przykład JDG", "JAN PRZYKŁADOWY", "5260250274")]
        for c, (short, name, nip) in zip(db.scalars(select(Company).order_by(Company.id)).all(), demo):
            c.short_name, c.name, c.nip = short, name, nip
            c.street, c.postal_code, c.city = "ul. Przykładowa 1", "00-001", "Warszawa"
            c.bank_account, c.bank_name, c.email, c.phone = "12 1020 0000 0000 0000 0000 0000", "Bank Demo", "biuro@example.com", ""
        db.commit()
        first = db.scalar(select(Company).order_by(Company.id))
        for name in ("Hurtownia Przykład Sp. z o.o.", "Anna Testowa", "Serwis Demo s.c."):
            db.add(Contractor(company_id=first.id, name=name, city="Kraków"))
        db.flush()
        hurt = db.scalar(select(Contractor).where(Contractor.name.like("Hurtownia%")))
        hurt.notes = "Płaci przelewem 14 dni. Decyzje: pan Nowak."
        # Fikcyjny NIP z wpisem z rejestrow (bez sieci: REJESTRY_WYLACZONE), do zrzutow GUS / bialej listy.
        hurt.nip, hurt.regon, hurt.krs = "1130000016", "000000000", "0000000000"
        hurt.street, hurt.postal_code, hurt.bank_account = "ul. Testowa 2", "30-001", "11 1140 0000 0000 0000 0000 0001"
        now = dt.datetime.now().replace(microsecond=0)
        db.add(NipRegistry(nip="1130000016", wl_status="Czynny", wl_checked_at=now, wl_json=json.dumps(
            {"status": "Czynny", "accounts": ["11114000000000000000000001", "22105000000000000000000002"]})))
        db.add(PurchaseInvoice(company_id=first.id, ksef_number="RECZNA-demo", invoice_number="FV 15/11/2026",
                               seller_nip="1130000016", seller_name="Hurtownia Przykład Sp. z o.o.", net=16260.16,
                               vat=3739.84, gross=20000, issue_date=dt.date(2026, 11, 20), due_date=dt.date(2026, 12, 4),
                               bank_account="33 1240 0000 0000 0000 0000 0003", wl_status="brak", wl_checked_at=now,
                               wl_request_id="demo-1234-5678"))
        db.add(ContractorNote(contractor_id=hurt.id, author="admin", at=dt.datetime(2026, 11, 27, 10, 15),
                              text="Rozmowa telefoniczna: chce ofertę na serwis kwartalny."))
        db.add(Product(company_id=first.id, name="Usługa serwisowa", unit="szt.", price_net=150, vat_rate="23",
                       is_service=True))
        db.commit()
        for buyer, price in (("Hurtownia Przykład Sp. z o.o.", "1200"), ("Anna Testowa", "350")):
            services.create_invoice_draft(db, "zrzuty", {"company": first.short_name, "buyer": {"name": buyer},
                                                         "items": [{"name": "Usługa serwisowa", "quantity": 1, "unit_price": price}]})
        # Sprzedaz z ostatnich 14 dni (wykres na Start) i jedna faktura po terminie, nowe zamowienie do potwierdzenia.
        today = dt.date.today()
        pattern = [900, 0, 2100, 1400, 3200, 0, 0, 1800, 2600, 1200, 4100, 2900, 0, 3400]
        for back, amount in zip(range(13, -1, -1), pattern):
            if not amount:
                continue
            d = today - dt.timedelta(days=back)
            inv = services.create_invoice_draft(db, "zrzuty", {
                "company": first.short_name, "buyer": {"name": "Anna Testowa" if back % 2 else "Serwis Demo s.c."},
                "issue_date": d.isoformat(), "due_days": 3 if back == 13 else 14,
                "items": [{"name": "Usługa serwisowa", "quantity": 1, "unit_price": str(amount)}]})
            services.issue_invoice(db, "zrzuty", inv.id)
        db.add(Order(company_id=first.id, issue_date=today, recipient_name="Serwis Demo s.c.", title="Serwis kwartalny",
                     total_gross=1845, due_date=today + dt.timedelta(days=5)))
        for org in db.scalars(select(Organisation)).all():
            features.set_enabled(db, org, "asystent_ai", True)
        db.commit()


def main(only: list[str]) -> int:
    tmp = Path(tempfile.mkdtemp(prefix="zrzuty-"))
    os.environ.update({
        "DATABASE_URL": f"sqlite:///{tmp / 'demo.db'}", "ADMIN_PASSWORD": "demo-haslo-zrzuty", "SECRET_KEY": "zrzuty",
        "MAIL_SYNC_MINUTES": "0", "KSEF_PURCHASE_SYNC_HOURS": "0", "RECURRING_CHECK_MINUTES": "0", "BANK_SYNC_HOURS": "0",
        "BACKGROUND_JOBS": "off", "REJESTRY_WYLACZONE": "1",
    })
    sys.path.insert(0, str(ROOT))
    import uvicorn
    from playwright.sync_api import sync_playwright

    from app.main import app

    port = _free_port()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.1)
    _demo_data()
    base = f"http://127.0.0.1:{port}"
    OUT.mkdir(parents=True, exist_ok=True)
    manifest_path = OUT / "zrzuty.json"
    old = {s["id"]: s for s in json.loads(manifest_path.read_text("utf-8")).get("screens", [])} if manifest_path.exists() else {}
    errors, done = [], {}
    with sync_playwright() as p:
        exe = os.environ.get("CHROMIUM_PATH")  # np. /opt/pw-browsers/chromium, gdy przegladarka jest gdzie indziej
        args = ["--lang=pl-PL"]  # polskie napisy przegladarki (pole pliku, daty)
        browser = (p.chromium.launch(executable_path=exe, args=args) if exe else p.chromium.launch(args=args))
        page = browser.new_page(viewport={"width": WIDTH, "height": 800}, device_scale_factor=1, locale="pl-PL",
                                color_scheme="light")
        # Przegladarka bez okna zawsze blokuje powiadomienia; zrzut ma pokazac stan przed klikniecie "Wlacz".
        page.add_init_script("if (window.Notification) Object.defineProperty(Notification, 'permission', {get: () => 'default'});")
        page.goto(base + "/login")
        page.fill("input[name=login]", "admin")
        page.fill("input[name=password]", "demo-haslo-zrzuty")
        page.click("button")
        page.wait_for_load_state("networkidle")
        for s in SCREENS:
            if only and s["id"] not in only:
                continue
            page.set_viewport_size({"width": WIDTH, "height": 800})
            page.goto(base + s["page"])
            page.wait_for_load_state("networkidle")
            # Okno tak wysokie jak strona: menu boczne i przycisk Pomoc sa na swoich miejscach, bez przewijania.
            full = min(page.evaluate("() => document.documentElement.scrollHeight"), 3000)
            page.set_viewport_size({"width": WIDTH, "height": max(800, full)})
            missing = page.evaluate("(steps) => window.SygPomoc.highlight(steps, {keep: true, scroll: false})", s["steps"])
            if missing:
                errors.append(f"{s['id']}: na stronie {s['page']} brak elementów nr {missing}")
                continue
            boxes = page.evaluate("() => Array.from(document.querySelectorAll('.pz-hl')).map(b => b.getBoundingClientRect())"
                                  ".map(r => [r.top + window.scrollY, r.bottom + window.scrollY])")
            vh = max(800, full)
            top = max(0, min(b[0] for b in boxes) - 160)
            height = min(max(520, max(b[1] for b in boxes) + 160 - top), 1400)
            if top + height > vh:
                top = max(0, vh - height)
            image = s["id"] + ".png"
            page.screenshot(path=str(OUT / image), clip={"x": 0, "y": top, "width": WIDTH, "height": height})
            done[s["id"]] = {**s, "image": image}
        browser.close()
    server.should_exit = True
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    screens = []
    for s in SCREENS:
        if s["id"] in done:
            screens.append(done[s["id"]])
        elif s["id"] in old and (OUT / old[s["id"]]["image"]).exists():
            screens.append({**s, "image": old[s["id"]]["image"]})  # nie odswiezany teraz: zostaje poprzedni plik
    manifest_path.write_text(json.dumps({"generated": dt.date.today().isoformat(), "commit": commit, "screens": screens},
                                        ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"Zrzuty: {len(done)} zapisane w {OUT.relative_to(ROOT)}")
    for e in errors:
        print("BŁĄD:", e)
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
