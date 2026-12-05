"""Model danych: firmy, kontrahenci, auta, faktury."""
from __future__ import annotations

import datetime as dt
from decimal import Decimal

from sqlalchemy import false as sa_false
from sqlalchemy import true as sa_true
from sqlalchemy import BigInteger, Date, DateTime, ForeignKey, Index, Integer, LargeBinary, Numeric, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from . import clock
from . import calc
from .db import Base
from .storage import StoredFile

Money = Numeric(14, 2)


class Company(Base):
    """Firma wystawiajaca faktury (Margot, ARI ERDMANN WORLDS)."""

    __tablename__ = "companies"

    id: Mapped[int] = mapped_column(primary_key=True)
    # Organizacja (klient abonamentu), do ktorej nalezy firma. Etap B: NULL tylko w starej bazie do migracji 0100.
    organisation_id: Mapped[int | None] = mapped_column(ForeignKey("organisations.id"), nullable=True, index=True)
    short_name: Mapped[str] = mapped_column(String(40))  # do przelacznika, np. "Margot"
    name: Mapped[str] = mapped_column(String(300))  # pelna nazwa na fakturze
    nip: Mapped[str] = mapped_column(String(20), default="")
    street: Mapped[str] = mapped_column(String(200), default="")
    postal_code: Mapped[str] = mapped_column(String(10), default="")
    city: Mapped[str] = mapped_column(String(100), default="")
    bank_name: Mapped[str] = mapped_column(String(100), default="")
    bank_account: Mapped[str] = mapped_column(String(40), default="")
    email: Mapped[str] = mapped_column(String(200), default="")
    phone: Mapped[str] = mapped_column(String(40), default="")
    issue_place: Mapped[str] = mapped_column(String(100), default="")
    # Wzorce numeracji: {nr} kolejny numer, {MM} miesiac, {RRRR} rok.
    pattern_vat: Mapped[str] = mapped_column(String(60), default="FV/{nr}/{MM}/{RRRR}")
    # Faktury VAT marza maja osobna serie numeracji.
    pattern_margin: Mapped[str] = mapped_column(String(60), default="FM/{nr}/{MM}/{RRRR}")
    pattern_proforma: Mapped[str] = mapped_column(String(60), default="PRO/{nr}/{MM}/{RRRR}")
    pattern_correction: Mapped[str] = mapped_column(String(60), default="FK/{nr}/{MM}/{RRRR}")
    pattern_advance: Mapped[str] = mapped_column(String(60), default="FZ/{nr}/{MM}/{RRRR}")
    pattern_wz: Mapped[str] = mapped_column(String(60), default="WZ/{nr}/{MM}/{RRRR}")
    pattern_pz: Mapped[str] = mapped_column(String(60), default="PZ/{nr}/{MM}/{RRRR}")
    pattern_offer: Mapped[str] = mapped_column(String(60), default="OF/{nr}/{MM}/{RRRR}")
    # "month" - numeracja od 1 co miesiac, "year" - co rok.
    numbering_reset: Mapped[str] = mapped_column(String(10), default="month")
    default_payment_days: Mapped[int] = mapped_column(Integer, default=7)
    # Wyglad faktury PDF: logo (PNG/JPEG) i wzor (INVOICE_TEMPLATES).
    logo: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    logo_type: Mapped[str] = mapped_column(String(20), default="")
    invoice_template: Mapped[str] = mapped_column(String(20), default="klasyczny", server_default="klasyczny")
    # KSeF: "off" (wylaczony), "test", "demo", "prod"; token KSeF zaszyfrowany kluczem z SECRET_KEY (app/secretbox.py).
    ksef_env: Mapped[str] = mapped_column(String(10), default="off")
    ksef_token_enc: Mapped[str] = mapped_column(Text, default="")
    # Logowanie: "token" albo "cert" (certyfikat KSeF: .crt jawnie, klucz prywatny zaszyfrowany secretboxem).
    ksef_auth: Mapped[str] = mapped_column(String(10), default="token")
    ksef_cert_pem: Mapped[str] = mapped_column(Text, default="")
    ksef_key_enc: Mapped[str] = mapped_column(Text, default="")
    # Faktury kosztowe z KSeF: data trwalego zapisu ostatniej pobranej (ISO), od niej kolejne pobranie.
    ksef_purchase_cursor: Mapped[str] = mapped_column(String(40), default="")
    ksef_purchase_synced_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    ksef_purchase_error: Mapped[str] = mapped_column(Text, default="")

    @property
    def address_lines(self) -> list[str]:
        return [x for x in (self.street, f"{self.postal_code} {self.city}".strip()) if x]


class OfferTemplate(Base):
    """Wzor oferty: gotowy tytul, tresc i pozycje, od ktorych zaczyna sie nowa oferte."""

    __tablename__ = "offer_templates"

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    title: Mapped[str] = mapped_column(String(300), default="")  # wewnetrzny tytul (dla zespolu)
    notes: Mapped[str] = mapped_column(Text, default="")
    prices_gross: Mapped[bool] = mapped_column(default=False)
    valid_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    items_json: Mapped[str] = mapped_column(Text, default="[]")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now())


OFFER_PDF_TEMPLATES = {"katalog": "Katalog – duże zdjęcia i opisy", "galeria": "Galeria – kafelki ze zdjęciami",
                       "zwiezla": "Zwięzła – elegancka tabela bez zdjęć",
                       "prezentacja": "Prezentacja – strona tytułowa i zestawienie"}
INVOICE_TEMPLATES = {"klasyczny": "Klasyczny", "nowoczesny": "Nowoczesny (niebieski)", "elegancki": "Elegancki"}


class Contractor(Base):
    """Kontrahent jednej firmy (kazda firma ma swoja baze klientow)."""

    __tablename__ = "contractors"

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", name="fk_contractors_company"), index=True)
    name: Mapped[str] = mapped_column(String(300))
    # Nazwa skrocona (jak w Firmao): na karcie, listach i w wyszukiwaniu. Na fakturze, PDF i w KSeF zawsze pelna nazwa.
    short_name: Mapped[str] = mapped_column(String(120), default="", server_default="")
    is_company: Mapped[bool] = mapped_column(default=True)  # False = osoba prywatna
    nip: Mapped[str] = mapped_column(String(20), default="")
    pesel: Mapped[str] = mapped_column(String(11), default="")
    street: Mapped[str] = mapped_column(String(200), default="")
    postal_code: Mapped[str] = mapped_column(String(10), default="")
    city: Mapped[str] = mapped_column(String(100), default="")
    country: Mapped[str] = mapped_column(String(2), default="PL")
    email: Mapped[str] = mapped_column(String(200), default="")
    # Osobny adres na faktury (np. ksiegowosc@...). Pusty = faktury ida na e-mail kontaktowy.
    invoice_email: Mapped[str] = mapped_column(String(300), default="", server_default="")
    phone: Mapped[str] = mapped_column(String(40), default="")
    # Drugi numer (wlasciciel 4.12.2026: klientki salonow czesto maja dwa telefony; szukamy po obu).
    phone2: Mapped[str] = mapped_column(String(40), default="", server_default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    website: Mapped[str] = mapped_column(String(200), default="")
    customer_type: Mapped[str] = mapped_column(String(20), default="", server_default="")  # CUSTOMER_TYPES
    regon: Mapped[str] = mapped_column(String(20), default="", server_default="")
    krs: Mapped[str] = mapped_column(String(20), default="", server_default="")
    bank_account: Mapped[str] = mapped_column(String(40), default="", server_default="")
    corr_address: Mapped[str] = mapped_column(String(300), default="", server_default="")  # adres korespondencyjny
    next_contact: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    # Faktury dla tego kontrahenta ida do KSeF od razu po wystawieniu (takze cykliczne).
    ksef_auto: Mapped[bool] = mapped_column(default=False, server_default=sa_false())
    # Jednostka (np. szkola), dla ktorej nabywca na fakturze jest kto inny (np. powiat): nowa faktura dla niej
    # wpisuje tego nabywce, a ja jako odbiorce z rola invoice_role (app/recipient.py ROLES, KSeF Podmiot3).
    invoice_buyer_id: Mapped[int | None] = mapped_column(
        ForeignKey("contractors.id", ondelete="SET NULL", name="fk_contractors_invoice_buyer"), nullable=True)
    invoice_role: Mapped[str] = mapped_column(String(3), default="", server_default="")
    # Skad pochodzi (np. "firmao:123"), do ponownego importu bez dubli.
    source_ref: Mapped[str] = mapped_column(String(120), default="", index=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now())

    contacts: Mapped[list["Contact"]] = relationship(back_populates="contractor", order_by="Contact.last_name")
    invoice_buyer: Mapped["Contractor | None"] = relationship(remote_side=[id], foreign_keys=[invoice_buyer_id])
    note_rows: Mapped[list["ContractorNote"]] = relationship(back_populates="contractor", cascade="all, delete-orphan",
                                                            order_by="ContractorNote.at.desc()")

    @property
    def address_lines(self) -> list[str]:
        return [x for x in (self.street, f"{self.postal_code} {self.city}".strip()) if x]

    @property
    def invoice_to(self) -> str:
        """Adres, na ktory wysylamy faktury: e-mail do faktur, a gdy go nie ma, kontaktowy (pierwszy z listy)."""
        for raw in (self.invoice_email, self.email):
            first = (raw or "").replace(";", ",").split(",")[0].strip()
            if first:
                return first
        return ""

    @property
    def label(self) -> str:
        """Nazwa do wyswietlania w programie: skrocona, a gdy jej nie ma, pelna (dokumenty zawsze pelna)."""
        return self.short_name or self.name

    @property
    def customer_type_label(self) -> str:
        return CUSTOMER_TYPES.get(self.customer_type, self.customer_type)


CUSTOMER_TYPES = {"CUSTOMER": "Klient", "SUPPLIER": "Dostawca", "PARTNER": "Partner", "SUBCONTRACTOR": "Podwykonawca",
                  "PRODUCER": "Producent", "INVESTOR": "Inwestor", "COMPETITION": "Konkurencja", "OTHER": "Inny"}

SMS_STATUSES = {"waiting": "czeka na bramkę SMS", "sent": "wysłany", "delivered": "doręczony",
                "undelivered": "niedoręczony", "test": "wysłany (test)", "error": "błąd", "received": "odebrany"}


class SmsMessage(Base):
    """SMS do (albo od) kontrahenta. Bez podlaczonej bramki zostaje zapisany jako 'waiting' i widoczny w historii."""

    __tablename__ = "sms_messages"

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), index=True)
    contractor_id: Mapped[int | None] = mapped_column(ForeignKey("contractors.id", ondelete="SET NULL"), nullable=True,
                                                      index=True)
    contact_id: Mapped[int | None] = mapped_column(ForeignKey("contacts.id", ondelete="SET NULL"), nullable=True)
    # przypomnienie o wizycie: ktora wizyta (zeby nie przypomniec dwa razy)
    appointment_id: Mapped[int | None] = mapped_column(
        ForeignKey("appointments.id", ondelete="SET NULL", name="fk_sms_messages_appointment"), nullable=True,
        index=True)
    direction: Mapped[str] = mapped_column(String(3), default="out")
    phone: Mapped[str] = mapped_column(String(40))
    body: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(12), default="waiting")
    provider_ref: Mapped[str] = mapped_column(String(100), default="")
    error: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[str] = mapped_column(String(100), default="")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now())
    sent_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)

    contractor: Mapped[Contractor | None] = relationship()

    @property
    def status_label(self) -> str:
        return SMS_STATUSES.get(self.status, self.status)


class Contact(Base):
    """Osoba kontaktowa jednej firmy, zwykle pracownik klienta."""

    __tablename__ = "contacts"

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", name="fk_contacts_company"), index=True)
    contractor_id: Mapped[int | None] = mapped_column(ForeignKey("contractors.id", ondelete="SET NULL"),
                                                      nullable=True, index=True)
    first_name: Mapped[str] = mapped_column(String(100), default="")
    last_name: Mapped[str] = mapped_column(String(100), default="")
    position: Mapped[str] = mapped_column(String(150), default="")
    email: Mapped[str] = mapped_column(String(200), default="")
    phone: Mapped[str] = mapped_column(String(40), default="")
    phone2: Mapped[str] = mapped_column(String(40), default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    source_ref: Mapped[str] = mapped_column(String(120), default="", index=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now())

    contractor: Mapped[Contractor | None] = relationship(back_populates="contacts")

    @property
    def name(self) -> str:
        return f"{self.first_name} {self.last_name}".strip() or self.email or f"Osoba #{self.id}"


class ContractorNote(Base):
    """Notatka przy kontrahencie (jak notatki handlowe w Firmao): data, kto, tresc."""

    __tablename__ = "contractor_notes"

    id: Mapped[int] = mapped_column(primary_key=True)
    contractor_id: Mapped[int] = mapped_column(ForeignKey("contractors.id", ondelete="CASCADE"), index=True)
    contact_id: Mapped[int | None] = mapped_column(ForeignKey("contacts.id", ondelete="SET NULL"), nullable=True)
    at: Mapped[dt.datetime] = mapped_column(DateTime)
    author: Mapped[str] = mapped_column(String(100), default="")
    text: Mapped[str] = mapped_column(Text, default="")
    source_ref: Mapped[str] = mapped_column(String(120), default="", index=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now())

    contractor: Mapped[Contractor] = relationship(back_populates="note_rows")
    contact: Mapped[Contact | None] = relationship()


CAR_STATUSES = {"available": "Na placu", "reserved": "Zarezerwowany", "sold": "Sprzedany"}


class Car(Base):
    """Auto na placu z cena zakupu (do liczenia zysku na aucie)."""

    __tablename__ = "cars"

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    make: Mapped[str] = mapped_column(String(60))
    model: Mapped[str] = mapped_column(String(80), default="")
    vin: Mapped[str] = mapped_column(String(17), default="")
    year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    mileage_km: Mapped[int | None] = mapped_column(Integer, nullable=True)
    registration: Mapped[str] = mapped_column(String(15), default="")
    purchase_date: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    purchase_price: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    purchase_document: Mapped[str] = mapped_column(String(120), default="")  # np. umowa kupna, faktura VAT-marza
    asking_price: Mapped[Decimal | None] = mapped_column(Money, nullable=True)
    status: Mapped[str] = mapped_column(String(12), default="available")
    notes: Mapped[str] = mapped_column(Text, default="")

    company: Mapped[Company] = relationship()

    @property
    def label(self) -> str:
        parts = [self.make, self.model]
        if self.year:
            parts.append(str(self.year))
        return " ".join(p for p in parts if p)

    @property
    def status_label(self) -> str:
        return CAR_STATUSES.get(self.status, self.status)


INVOICE_KINDS = {
    "vat": "Faktura VAT",
    "proforma": "Faktura proforma",
    "advance": "Faktura zaliczkowa",
    "final": "Faktura końcowa",
    "correction": "Faktura korygująca",
}
# Rodzaje, ktore mozna zalozyc od zera (korekte robi sie z wystawionej faktury, koncowa z zaliczkowej).
NEW_KINDS = ("vat", "proforma", "advance")
# Serie numeracji: faktura koncowa idzie w serii zwyklych faktur VAT, faktura VAT marza ma swoja serie ("margin").
NUMBER_SERIES = {"vat": "vat", "final": "vat", "proforma": "proforma", "advance": "advance", "correction": "correction"}
# Procedura marzy (art. 119 i 120 ustawy o VAT): kod pola FA(3) P_PMarzy_* -> wyrazy obowiazkowe na fakturze
# (art. 106e ust. 1 pkt 19-20). Marza jest cecha faktury VAT (i jej proformy oraz korekty), nie osobnym rodzajem.
MARGIN_PROCEDURES = {
    "3_1": "procedura marży – towary używane",
    "3_2": "procedura marży – dzieła sztuki",
    "3_3": "procedura marży – przedmioty kolekcjonerskie i antyki",
    "2": "procedura marży dla biur podróży",
}
# Rodzaje, ktore moga byc w procedurze marzy (korekta dziedziczy ja z faktury korygowanej).
MARGIN_KINDS = ("vat", "proforma", "correction")
# Stawka VAT od marzy: stawka wlasciwa dla towaru lub uslugi.
MARGIN_RATES = ["23", "8", "5"]
VAT_RATES = ["23", "8", "5", "0", "zw", "np"]
PAYMENT_METHODS = {"transfer": "Przelew", "cash": "Gotówka", "card": "Karta", "compensation": "Kompensata",
                   "online": "Płatność online"}


class Invoice(Base):
    __tablename__ = "invoices"
    __table_args__ = (UniqueConstraint("company_id", "number", name="uq_invoice_number"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    kind: Mapped[str] = mapped_column(String(10))  # INVOICE_KINDS
    status: Mapped[str] = mapped_column(String(10), default="draft")  # draft / issued
    number: Mapped[str | None] = mapped_column(String(60), nullable=True)
    seq: Mapped[int | None] = mapped_column(Integer, nullable=True)
    issue_date: Mapped[dt.date] = mapped_column(Date)
    sale_date: Mapped[dt.date] = mapped_column(Date)
    issue_place: Mapped[str] = mapped_column(String(100), default="")
    due_date: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    payment_method: Mapped[str] = mapped_column(String(15), default="transfer")
    paid: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    prices_gross: Mapped[bool] = mapped_column(default=True)  # ceny pozycji wpisane brutto

    contractor_id: Mapped[int | None] = mapped_column(ForeignKey("contractors.id"), nullable=True)
    # Kopia danych nabywcy z chwili wystawienia (faktura sie nie zmienia, gdy zmienimy kontrahenta).
    buyer_name: Mapped[str] = mapped_column(String(300), default="")
    buyer_nip: Mapped[str] = mapped_column(String(20), default="")
    buyer_address: Mapped[str] = mapped_column(Text, default="")
    buyer_country: Mapped[str] = mapped_column(String(2), default="PL", server_default="PL")  # kod kraju (KSeF KodKraju)
    # Odbiorca inny niz nabywca (app/recipient.py): KSeF Podmiot3 z rola recipient_role, na PDF pod nabywca.
    recipient_contractor_id: Mapped[int | None] = mapped_column(ForeignKey("contractors.id", ondelete="SET NULL", name="fk_invoices_recipient_contractor"), nullable=True)
    recipient_name: Mapped[str] = mapped_column(String(300), default="", server_default="")
    recipient_nip: Mapped[str] = mapped_column(String(20), default="", server_default="")
    recipient_address: Mapped[str] = mapped_column(Text, default="", server_default="")
    recipient_country: Mapped[str] = mapped_column(String(2), default="PL", server_default="PL")
    recipient_role: Mapped[str] = mapped_column(String(3), default="", server_default="")

    car_id: Mapped[int | None] = mapped_column(ForeignKey("cars.id"), nullable=True)
    # Informacje widoczne na dokumencie (PDF i KSeF: Stopka/Informacje/StopkaFaktury).
    notes: Mapped[str] = mapped_column(Text, default="")
    # Informacje niewidoczne na dokumencie: tylko w programie (nigdy na PDF, w mailu ani w KSeF).
    internal_notes: Mapped[str] = mapped_column(Text, default="", server_default="")

    # Korekta: faktura korygowana. Faktura VAT z proformy: ta proforma.
    related_id: Mapped[int | None] = mapped_column(ForeignKey("invoices.id"), nullable=True)
    correction_reason: Mapped[str] = mapped_column(Text, default="")
    # Zaliczkowa: otrzymana zaliczka brutto (wpisywana) i wartosc calego zamowienia brutto (z pozycji).
    advance_gross: Mapped[Decimal | None] = mapped_column(Money, nullable=True)
    order_total: Mapped[Decimal | None] = mapped_column(Money, nullable=True)
    # Zaliczkowa: faktura koncowa, ktora ja rozlicza.
    settled_by_id: Mapped[int | None] = mapped_column(ForeignKey("invoices.id"), nullable=True)

    total_net: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    total_vat: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    total_gross: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    # Stawka "zw": podstawa prawna zwolnienia (FA(3) P_19A).
    exemption_basis: Mapped[str] = mapped_column(String(256), default="")
    # Mechanizm podzielonej platnosci (FA(3) P_18A).
    split_payment: Mapped[bool] = mapped_column(default=False)

    # KSeF: status "" (nie wysylano) / "sent" (w trakcie) / "accepted" / "rejected" / "error"
    ksef_status: Mapped[str] = mapped_column(String(10), default="")
    ksef_env: Mapped[str] = mapped_column(String(10), default="")
    ksef_number: Mapped[str] = mapped_column(String(40), default="")
    ksef_session_ref: Mapped[str] = mapped_column(String(40), default="")
    ksef_invoice_ref: Mapped[str] = mapped_column(String(40), default="")
    ksef_message: Mapped[str] = mapped_column(Text, default="")
    ksef_sent_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    # Wyslany XML (do kodu QR liczy sie skrot dokladnie tego pliku) i UPO.
    ksef_xml: Mapped[str] = mapped_column(Text, default="")
    ksef_hash: Mapped[str] = mapped_column(String(64), default="")
    ksef_upo: Mapped[str] = mapped_column(Text, default="")

    # Faktura wystawiona z faktury cyklicznej.
    recurring_id: Mapped[int | None] = mapped_column(ForeignKey("recurring_invoices.id", ondelete="SET NULL"),
                                                     nullable=True, index=True)
    # Marka (logo) na PDF i w mailach; NULL = logo firmy (app/brands.py).
    brand_id: Mapped[int | None] = mapped_column(ForeignKey("company_brands.id", ondelete="SET NULL"), nullable=True)
    brand: Mapped["CompanyBrand | None"] = relationship()
    # Konto do przelewu wybrane na dokumencie (kopia z chwili wyboru/wystawienia); "" = konto domyslne firmy.
    bank_account: Mapped[str] = mapped_column(String(40), default="", server_default="")
    bank_name: Mapped[str] = mapped_column(String(100), default="", server_default="")
    # Przypomnienia o platnosci wyslane mailem.
    reminder_count: Mapped[int] = mapped_column(Integer, default=0)
    last_reminder_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)

    # Procedura marzy: "" (zwykla faktura) albo klucz MARGIN_PROCEDURES. Suma marz pozycji (do ewidencji, nie na PDF).
    margin_procedure: Mapped[str] = mapped_column(String(3), default="", server_default="")
    margin_total: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))

    source_ref: Mapped[str] = mapped_column(String(120), default="", index=True)  # np. "firmao:123"
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now())

    company: Mapped[Company] = relationship()
    contractor: Mapped[Contractor | None] = relationship(foreign_keys=[contractor_id])
    car: Mapped[Car | None] = relationship()
    items: Mapped[list[InvoiceItem]] = relationship(
        back_populates="invoice", cascade="all, delete-orphan", order_by="InvoiceItem.position"
    )
    related: Mapped[Invoice | None] = relationship(remote_side="Invoice.id", foreign_keys=[related_id])
    settled_by: Mapped[Invoice | None] = relationship(
        remote_side="Invoice.id", foreign_keys=[settled_by_id], back_populates="advances"
    )
    advances: Mapped[list[Invoice]] = relationship(
        foreign_keys=[settled_by_id], back_populates="settled_by", order_by="Invoice.issue_date"
    )
    payments: Mapped[list["InvoicePayment"]] = relationship(
        back_populates="invoice", cascade="all, delete-orphan", order_by="InvoicePayment.date"
    )

    @property
    def notes_editable(self) -> bool:
        """Informacje widoczne na dokumencie mozna zmienic, dopoki faktura nie poszla do KSeF: szkic, proforma
        i wystawiona faktura jeszcze niewyslana (albo odrzucona/blad). Po wyslaniu do KSeF (i w archiwum z Firmao)
        tresc dokumentu jest juz ustalona, zmiana tylko korekta."""
        return self.status == "draft" or self.kind == "proforma" or self.ksef_status in ("", "rejected", "error")

    @property
    def days_overdue(self) -> int:
        if self.due_date is None or self.to_pay <= 0:
            return 0
        return max(0, (clock.today_local() - self.due_date).days)

    @property
    def before_items(self) -> list[InvoiceItem]:
        """Korekta: pozycje przed korekta (stan z faktury korygowanej)."""
        return [i for i in self.items if i.is_before]

    @property
    def after_items(self) -> list[InvoiceItem]:
        """Pozycje faktury; w korekcie stan po korekcie."""
        return [i for i in self.items if not i.is_before]

    @property
    def is_margin(self) -> bool:
        return bool(self.margin_procedure)

    @property
    def margin_note(self) -> str:
        """Wyrazy obowiazkowe na fakturze w procedurze marzy."""
        return MARGIN_PROCEDURES.get(self.margin_procedure or "", "")

    @property
    def kind_label(self) -> str:
        if self.margin_procedure and self.kind == "vat":
            return "Faktura VAT marża"
        if self.margin_procedure and self.kind == "proforma":
            return "Faktura proforma (VAT marża)"
        return INVOICE_KINDS.get(self.kind, self.kind)

    @property
    def payment_label(self) -> str:
        return PAYMENT_METHODS.get(self.payment_method, self.payment_method)

    @property
    def is_accounting(self) -> bool:
        """Proforma nie jest faktura w rozumieniu VAT (nie liczy sie do sprzedazy, nie idzie do KSeF)."""
        return self.kind != "proforma"

    @property
    def to_pay(self) -> Decimal:
        return (self.total_gross or Decimal("0")) - (self.paid or Decimal("0"))

    @property
    def display_number(self) -> str:
        return self.number or f"Szkic #{self.id}"

    @property
    def pay_account(self) -> str:
        """Numer konta na dokumencie: wybrany (kopia) albo domyslny firmy."""
        if self.bank_account:
            return self.bank_account
        return (self.company.bank_account or "") if self.company is not None else ""

    @property
    def pay_bank_name(self) -> str:
        if self.bank_account:
            return self.bank_name or ""
        return (self.company.bank_name or "") if self.company is not None else ""


class InvoiceItem(Base):
    __tablename__ = "invoice_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    invoice_id: Mapped[int] = mapped_column(ForeignKey("invoices.id", ondelete="CASCADE"))
    position: Mapped[int] = mapped_column(Integer, default=1)
    name: Mapped[str] = mapped_column(String(500))
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 3), default=Decimal("1"))
    unit: Mapped[str] = mapped_column(String(10), default="szt.")
    unit_price: Mapped[Decimal] = mapped_column(Money)  # netto albo brutto, wg invoice.prices_gross
    vat_rate: Mapped[str] = mapped_column(String(3), default="23")
    net: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    vat: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    gross: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    # Procedura marzy: laczna cena nabycia pozycji i marza (kwota od nabywcy minus cena nabycia).
    # Na zwyklej fakturze obie sa NULL. net = podstawa opodatkowania (marza bez VAT), vat = VAT od marzy.
    purchase_price: Mapped[Decimal | None] = mapped_column(Money, nullable=True)
    margin: Mapped[Decimal | None] = mapped_column(Money, nullable=True)
    # Korekta: True dla pozycji "przed korekta" (kopia z faktury korygowanej).
    is_before: Mapped[bool] = mapped_column(default=False)
    product_id: Mapped[int | None] = mapped_column(ForeignKey("products.id", ondelete="SET NULL"))

    invoice: Mapped[Invoice] = relationship(back_populates="items")
    product: Mapped["Product | None"] = relationship()


class NumberSequence(Base):
    """Licznik numerow: osobny dla firmy, rodzaju faktury i okresu."""

    __tablename__ = "number_sequences"
    __table_args__ = (UniqueConstraint("company_id", "kind", "period", name="uq_sequence"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    kind: Mapped[str] = mapped_column(String(10))
    period: Mapped[str] = mapped_column(String(7))  # "2027" albo "2027-01"
    last: Mapped[int] = mapped_column(Integer, default=0)


# --- dostep dla Claude (OAuth, klucze API) i dziennik zmian -----------------

SCOPES = {
    # Opisy musza mowic wszystko, co daje uprawnienie (5.12.2026: odczyt obejmuje tez poczte i produkty,
    # a "issue" takze wysylke do KSeF i wysylke maili).
    "read": "Odczyt faktur, kontrahentów, produktów, aut i poczty",
    "write": "Szkice faktur, nowe auta i kontrahenci, płatności",
    "issue": "Wystawianie faktur (nadanie numeru), wysyłka do KSeF i wysyłka maili",
}


class OAuthClient(Base):
    """Aplikacja zarejestrowana przez OAuth (np. konektor Claude)."""

    __tablename__ = "oauth_clients"

    id: Mapped[int] = mapped_column(primary_key=True)
    client_id: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(200), default="")
    redirect_uris: Mapped[str] = mapped_column(Text, default="")  # jeden adres w linii
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now())


class AuthCode(Base):
    __tablename__ = "oauth_codes"

    id: Mapped[int] = mapped_column(primary_key=True)
    code_hash: Mapped[str] = mapped_column(String(64), unique=True)
    client_id: Mapped[str] = mapped_column(String(64))
    redirect_uri: Mapped[str] = mapped_column(Text)
    code_challenge: Mapped[str] = mapped_column(String(128))
    scopes: Mapped[str] = mapped_column(String(100))
    resource: Mapped[str] = mapped_column(Text, default="")
    expires_at: Mapped[dt.datetime] = mapped_column(DateTime)
    used: Mapped[bool] = mapped_column(default=False)
    organisation_id: Mapped[int | None] = mapped_column(Integer, nullable=True)


class ApiToken(Base):
    """Token dostepu (access/refresh z OAuth albo staly klucz API). W bazie tylko skrot SHA-256."""

    __tablename__ = "api_tokens"

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(10))  # access / refresh / key
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(200), default="")
    client_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    grant_id: Mapped[str] = mapped_column(String(32), default="")  # wspolny dla access i refresh z jednej zgody
    # Organizacja, ktorej dane widzi token (etap B). NULL tylko w tokenach sprzed migracji 0100.
    organisation_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    scopes: Mapped[str] = mapped_column(String(100))
    expires_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    revoked: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now())
    last_used_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)

    @property
    def scope_list(self) -> list[str]:
        return self.scopes.split()


class AuditLog(Base):
    """Kto, co i kiedy zmienil (www albo Claude/API)."""

    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now())
    actor: Mapped[str] = mapped_column(String(200))
    action: Mapped[str] = mapped_column(String(60))
    company_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    entity: Mapped[str] = mapped_column(String(30), default="")
    entity_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    summary: Mapped[str] = mapped_column(Text, default="")


class Product(Base):
    """Produkt z katalogu jednej firmy: kod, cena, VAT, opis i zdjecia."""

    __tablename__ = "products"

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", name="fk_products_company"), index=True)
    code: Mapped[str] = mapped_column(String(60), default="", index=True)
    name: Mapped[str] = mapped_column(String(300))
    unit: Mapped[str] = mapped_column(String(20), default="szt.")
    price_net: Mapped[Decimal | None] = mapped_column(Money)
    vat_rate: Mapped[str] = mapped_column(String(5), default="23")
    ean: Mapped[str] = mapped_column(String(20), default="")
    description: Mapped[str] = mapped_column(Text, default="")
    active: Mapped[bool] = mapped_column(default=True)
    # Usluga (dojazd, roboczogodziny...) nie ma stanu magazynowego.
    is_service: Mapped[bool] = mapped_column(default=False)
    # Modul Wizyty: ile trwa usluga (minuty); 0 = nie podano (wizyta dostaje 30 minut).
    duration_minutes: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    stock: Mapped[Decimal] = mapped_column(Numeric(12, 3), default=Decimal("0"))
    # Skad pochodzi (np. "firmao:123", "shopify:gid"), do ponownego importu bez dubli.
    source_ref: Mapped[str] = mapped_column(String(120), default="", index=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())

    photos: Mapped[list["ProductPhoto"]] = relationship(
        back_populates="product", cascade="all, delete-orphan", order_by="ProductPhoto.position",
    )

    @property
    def price_gross(self) -> Decimal | None:
        if self.price_net is None:
            return None
        pct = Decimal(self.vat_rate) if self.vat_rate.isdigit() else Decimal("0")
        return (self.price_net * (100 + pct) / 100).quantize(Decimal("0.01"))

    @property
    def label(self) -> str:
        return f"{self.code} · {self.name}" if self.code else self.name


class ProductPhoto(StoredFile, Base):
    """Zdjecie produktu (plik w bazie albo w magazynie plikow, app/storage.py; miniatura zawsze w bazie). JPEG max 1600 px + miniatura."""

    __tablename__ = "product_photos"
    STORAGE_KIND = "zdjecia"

    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    position: Mapped[int] = mapped_column(Integer, default=0)
    filename: Mapped[str] = mapped_column(String(200), default="")
    width: Mapped[int] = mapped_column(Integer, default=0)
    height: Mapped[int] = mapped_column(Integer, default=0)
    # Plik w bazie (kolumna "data") albo w magazynie plikow (storage_key); czytaj i zapisuj przez .data (app/storage.py).
    blob: Mapped[bytes | None] = mapped_column("data", LargeBinary, nullable=True)
    storage_key: Mapped[str] = mapped_column(String(120), default="", server_default="")
    size: Mapped[int] = mapped_column(Integer, default=0, server_default="0")  # rozmiar zdjecia (bez miniatury)
    thumb: Mapped[bytes] = mapped_column(LargeBinary)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now())

    product: Mapped[Product] = relationship(back_populates="photos")


CONTRACT_FILE_KINDS = {"contract": "umowa", "annex": "aneks", "termination": "wypowiedzenie", "protocol": "protokół",
                       "other": "inny dokument"}


class ContractFile(StoredFile, Base):
    """Skan umowy, aneksu itd. dodany recznie do umowy. Plik w bazie albo w magazynie plikow (app/storage.py)."""

    __tablename__ = "contract_files"
    STORAGE_KIND = "umowy"

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), index=True)
    recurring_id: Mapped[int] = mapped_column(ForeignKey("recurring_invoices.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(12), default="contract")  # CONTRACT_FILE_KINDS
    title: Mapped[str] = mapped_column(String(200), default="")
    doc_date: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    filename: Mapped[str] = mapped_column(String(200), default="")
    content_type: Mapped[str] = mapped_column(String(100), default="application/octet-stream")
    size: Mapped[int] = mapped_column(Integer, default=0)
    # Plik w bazie (kolumna "data") albo w magazynie plikow (storage_key); czytaj i zapisuj przez .data (app/storage.py).
    blob: Mapped[bytes | None] = mapped_column("data", LargeBinary, nullable=True)
    storage_key: Mapped[str] = mapped_column(String(120), default="", server_default="")
    added_by: Mapped[str] = mapped_column(String(60), default="")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now())

    @property
    def kind_label(self) -> str:
        return CONTRACT_FILE_KINDS.get(self.kind, self.kind)


class ContractorFile(StoredFile, Base):
    """Plik dodany recznie na karcie kontrahenta (skan, zdjecie, dokument). Plik w bazie albo w magazynie plikow (app/storage.py)."""

    __tablename__ = "contractor_files"
    STORAGE_KIND = "kontrahenci"

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), index=True)
    contractor_id: Mapped[int] = mapped_column(ForeignKey("contractors.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(200), default="")
    filename: Mapped[str] = mapped_column(String(200), default="")
    content_type: Mapped[str] = mapped_column(String(100), default="application/octet-stream")
    size: Mapped[int] = mapped_column(Integer, default=0)
    # Plik w bazie (kolumna "data") albo w magazynie plikow (storage_key); czytaj i zapisuj przez .data (app/storage.py).
    blob: Mapped[bytes | None] = mapped_column("data", LargeBinary, nullable=True)
    storage_key: Mapped[str] = mapped_column(String(120), default="", server_default="")
    added_by: Mapped[str] = mapped_column(String(60), default="")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now())


class AppSetting(Base):
    """Ustawienia programu zmieniane w aplikacji (np. skrot hasla administratora)."""

    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    value: Mapped[str] = mapped_column(Text, default="")


BANK_STATES = ("auto", "manual", "suggested", "none", "ignored", "out", "settled", "own", "payout", "check")


class BankTransaction(Base):
    """Operacja z wyciagu bankowego (MT940). Wplyw moze byc zaksiegowany na fakture."""

    __tablename__ = "bank_transactions"
    __table_args__ = (
        UniqueConstraint("company_id", "fingerprint", name="uq_bank_tx_fingerprint"),
        Index("ix_bank_tx_company_date", "company_id", "booking_date"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    account: Mapped[str] = mapped_column(String(40), default="")
    booking_date: Mapped[dt.date] = mapped_column(Date)
    value_date: Mapped[dt.date] = mapped_column(Date)
    amount: Mapped[Decimal] = mapped_column(Money)  # dodatnia = wplyw
    currency: Mapped[str] = mapped_column(String(3), default="PLN")
    title: Mapped[str] = mapped_column(Text, default="")
    counterparty: Mapped[str] = mapped_column(String(300), default="")
    counterparty_account: Mapped[str] = mapped_column(String(40), default="")
    op_code: Mapped[str] = mapped_column(String(5), default="")
    bank_ref: Mapped[str] = mapped_column(String(40), default="")
    fingerprint: Mapped[str] = mapped_column(String(64))
    source: Mapped[str] = mapped_column(String(200), default="")
    state: Mapped[str] = mapped_column(String(10), default="none")  # BANK_STATES
    invoice_id: Mapped[int | None] = mapped_column(ForeignKey("invoices.id", ondelete="SET NULL"), nullable=True)
    applied_amount: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now())

    company: Mapped[Company] = relationship()
    invoice: Mapped[Invoice | None] = relationship()
    # Jeden przelew na kilka faktur: invoice_id/applied_amount to pierwsza faktura, pozostale tutaj.
    extra: Mapped[list["BankAllocation"]] = relationship(back_populates="transaction", cascade="all, delete-orphan",
                                                         order_by="BankAllocation.id")


class BankAllocation(Base):
    """Czesc przelewu zaksiegowana na kolejna fakture (przelew na kilka faktur naraz)."""

    __tablename__ = "bank_allocations"

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    transaction_id: Mapped[int] = mapped_column(ForeignKey("bank_transactions.id", ondelete="CASCADE"), index=True)
    invoice_id: Mapped[int] = mapped_column(ForeignKey("invoices.id", ondelete="CASCADE"), index=True)
    amount: Mapped[Decimal] = mapped_column(Money)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now())

    transaction: Mapped[BankTransaction] = relationship(back_populates="extra")
    invoice: Mapped[Invoice] = relationship()


BANK_CONNECTION_STATES = ("pending", "active", "expired", "error", "closed")


class BankConnection(Base):
    """Polaczenie firmy z bankiem przez posrednika PSD2 (Enable Banking). Wlasciciel zgody: firma.

    session_id to identyfikator zgody u posrednika (nie jest haslem; klucz aplikacji jest w app_settings, zaszyfrowany).
    """

    __tablename__ = "bank_connections"
    __table_args__ = (Index("ix_bank_connections_company", "company_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    provider: Mapped[str] = mapped_column(String(20), default="enablebanking")
    aspsp_name: Mapped[str] = mapped_column(String(120), default="")
    aspsp_country: Mapped[str] = mapped_column(String(2), default="PL")
    psu_type: Mapped[str] = mapped_column(String(10), default="business")
    auth_state: Mapped[str] = mapped_column(String(64), default="")
    session_id: Mapped[str] = mapped_column(String(80), default="")
    valid_until: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    # [{"uid": "...", "iban": "PL..", "name": "...", "currency": "PLN"}]
    accounts_json: Mapped[str] = mapped_column(Text, default="[]")
    state: Mapped[str] = mapped_column(String(10), default="pending")  # BANK_CONNECTION_STATES
    last_sync: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    synced_until: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    last_error: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[str] = mapped_column(String(100), default="")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now())

    company: Mapped[Company] = relationship()

    @property
    def accounts(self) -> list[dict]:
        import json

        try:
            return json.loads(self.accounts_json or "[]")
        except ValueError:
            return []

    @property
    def days_left(self) -> int | None:
        if self.valid_until is None:
            return None
        return (self.valid_until - dt.datetime.now(dt.UTC).replace(tzinfo=None)).days


class CompanyBrand(Base):
    """Marka firmy: nazwa i logo do wyboru na dokumentach (faktura, oferta, umowa cykliczna) i w mailach."""

    __tablename__ = "company_brands"

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    logo: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    logo_type: Mapped[str] = mapped_column(String(20), default="")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now())


class CompanyBankAccount(Base):
    """Konto bankowe firmy. Jedno jest domyslne (lustro w companies.bank_account/bank_name); na dokumencie
    mozna wybrac inne. Dokument trzyma kopie numeru z chwili wystawienia (app/bank_accounts.py)."""

    __tablename__ = "company_bank_accounts"

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), index=True)
    label: Mapped[str] = mapped_column(String(100), default="", server_default="")  # np. "PLN", "EUR", "Allegro"
    bank_name: Mapped[str] = mapped_column(String(100), default="", server_default="")
    account: Mapped[str] = mapped_column(String(40), default="", server_default="")
    is_default: Mapped[bool] = mapped_column(default=False, server_default=sa_false())
    position: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now())

    @property
    def title(self) -> str:
        """Napis na liscie wyboru: opis, bank i numer."""
        head = " · ".join(x for x in (self.label, self.bank_name) if x)
        return f"{head}: {self.account}" if head else self.account


class MailBlock(Base):
    """Zablokowany nadawca firmy: adres (jan@x.pl) albo domena (@x.pl). Takich maili Sygnavo nie pobiera."""

    __tablename__ = "mail_blocks"

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    pattern: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now())


class MailImageTrust(Base):
    """Nadawca, od ktorego firma zawsze pokazuje obrazy z internetu w mailach (przez serwer posredniczacy Sygnavo)."""

    __tablename__ = "mail_image_trust"
    __table_args__ = (UniqueConstraint("company_id", "pattern", name="uq_mail_image_trust"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    pattern: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now())


class MailAccount(Base):
    """Skrzynka pocztowa firmy (IMAP do odbioru, SMTP do wysylki). Haslo zaszyfrowane (app/secretbox.py)."""

    __tablename__ = "mail_accounts"

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    email: Mapped[str] = mapped_column(String(200))
    display_name: Mapped[str] = mapped_column(String(200), default="")
    imap_host: Mapped[str] = mapped_column(String(200), default="")
    imap_port: Mapped[int] = mapped_column(Integer, default=993)
    smtp_host: Mapped[str] = mapped_column(String(200), default="")
    smtp_port: Mapped[int] = mapped_column(Integer, default=465)
    smtp_security: Mapped[str] = mapped_column(String(10), default="ssl")  # ssl / starttls
    username: Mapped[str] = mapped_column(String(200), default="")
    password_enc: Mapped[str] = mapped_column(Text, default="")
    signature: Mapped[str] = mapped_column(Text, default="")
    active: Mapped[bool] = mapped_column(default=True)
    # {"INBOX": {"validity": "...", "last": 123}, "Sent": {...}}
    sync_state: Mapped[str] = mapped_column(Text, default="{}")
    last_sync: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    last_error: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now())

    company: Mapped[Company] = relationship()
    # Marka (logo) domyslnie w mailach z tej skrzynki; NULL = logo firmy (app/brands.py).
    brand_id: Mapped[int | None] = mapped_column(ForeignKey("company_brands.id", ondelete="SET NULL"), nullable=True)
    brand: Mapped["CompanyBrand | None"] = relationship()

    @property
    def label(self) -> str:
        return f"{self.display_name} <{self.email}>" if self.display_name else self.email

    @property
    def history_status(self) -> str:
        from .mail.service import history_status
        return history_status(self)


def mail_visible():
    """Warunek: wiadomosc widoczna na kartach i w wyszukiwaniu (bez roboczych i spamu)."""
    from sqlalchemy import and_

    return and_(MailMessage.direction.in_(("in", "out")), MailMessage.box != "spam")


class MailMessage(Base):
    __tablename__ = "mail_messages"
    __table_args__ = (
        Index("ix_mail_account_date", "account_id", "date"),
        Index("ix_mail_contractor", "contractor_id"),
        Index("ix_mail_invoice", "invoice_id"),
        Index("ix_mail_msgid", "account_id", "message_id"),
        Index("ix_mail_send_at", "direction", "send_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("mail_accounts.id", ondelete="CASCADE"))
    # in / out / drf (robocza, tylko w Sygnavo) / sch (zaplanowana: wyjdzie o send_at, tylko w Sygnavo)
    direction: Mapped[str] = mapped_column(String(3), default="in")
    # Folder w Sygnavo: "" (Odebrane/Wyslane), "archiwum", "spam" (przeniesiony tez do spamu na serwerze).
    box: Mapped[str] = mapped_column(String(10), default="", server_default="")
    folder: Mapped[str] = mapped_column(String(200), default="")
    uid: Mapped[int | None] = mapped_column(Integer, nullable=True)
    message_id: Mapped[str] = mapped_column(String(300), default="")
    in_reply_to: Mapped[str] = mapped_column(String(300), default="")
    subject: Mapped[str] = mapped_column(String(500), default="")
    from_addr: Mapped[str] = mapped_column(String(200), default="")
    from_name: Mapped[str] = mapped_column(String(200), default="")
    to_addrs: Mapped[str] = mapped_column(Text, default="")
    cc_addrs: Mapped[str] = mapped_column(Text, default="")
    date: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    body_text: Mapped[str] = mapped_column(Text, default="")
    body_html: Mapped[str] = mapped_column(Text, default="")
    seen: Mapped[bool] = mapped_column(default=False)
    # Przeczytany w Sygnavo, a na serwerze poczty jeszcze nie: zadanie poczty ustawi \Seen przez IMAP.
    seen_push: Mapped[bool] = mapped_column(default=False, server_default=sa_false())
    # Zaplanowana wysylka: termin w czasie polskim (bez strefy), stan "" (czeka) / "sending" / "error".
    send_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    send_state: Mapped[str] = mapped_column(String(10), default="", server_default="")
    send_error: Mapped[str] = mapped_column(String(500), default="", server_default="")
    # Mail z historii Firmao mial tam zalacznik (Firmao nie oddaje plikow przez API); migracja 0134.
    firmao_attachment: Mapped[bool] = mapped_column(default=False, server_default=sa_false())
    send_meta: Mapped[str] = mapped_column(Text, default="", server_default="")  # JSON: marka, oferta, zamowienie
    contractor_id: Mapped[int | None] = mapped_column(ForeignKey("contractors.id", ondelete="SET NULL"), nullable=True)
    invoice_id: Mapped[int | None] = mapped_column(ForeignKey("invoices.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now())
    # Status doreczenia wyslanego maila (app/mail/dsn.py). dsn_track: mail wyslany, odkad Sygnavo sledzi zwroty
    # (starszych nie oceniamy). dsn_state: "" (brak zwrotu) / "bounced" / "delayed"; dsn_mail_id: mail ze zwrotem.
    # Na samym zwrocie dsn_for_id wskazuje wyslany mail, ktorego dotyczy.
    dsn_track: Mapped[bool] = mapped_column(default=False, server_default=sa_false())
    dsn_state: Mapped[str] = mapped_column(String(10), default="", server_default="")
    dsn_reason: Mapped[str] = mapped_column(String(300), default="", server_default="")
    dsn_detail: Mapped[str] = mapped_column(Text, default="", server_default="")
    dsn_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    dsn_mail_id: Mapped[int | None] = mapped_column(ForeignKey("mail_messages.id", ondelete="SET NULL"), nullable=True)
    dsn_for_id: Mapped[int | None] = mapped_column(ForeignKey("mail_messages.id", ondelete="SET NULL"), nullable=True)

    account: Mapped[MailAccount] = relationship()
    contractor: Mapped[Contractor | None] = relationship()
    invoice: Mapped[Invoice | None] = relationship()
    attachments: Mapped[list[MailAttachment]] = relationship(
        back_populates="message", cascade="all, delete-orphan", order_by="MailAttachment.id"
    )

    @property
    def snippet(self) -> str:
        # podglad na liscie: bez znacznikow pogrubienia z Firmao ("**Adres:**"), sama tresc maila bez zmian
        return " ".join((self.body_text or "").replace("**", "").split())[:160]

    @property
    def files(self) -> list[MailAttachment]:
        """Zalaczniki do pokazania na liscie (bez obrazkow osadzonych w tresci HTML)."""
        return [a for a in self.attachments if not a.inline]


class MailAttachment(StoredFile, Base):
    __tablename__ = "mail_attachments"
    STORAGE_KIND = "poczta"

    id: Mapped[int] = mapped_column(primary_key=True)
    message_id: Mapped[int] = mapped_column(ForeignKey("mail_messages.id", ondelete="CASCADE"), index=True)
    filename: Mapped[str] = mapped_column(String(300), default="")
    content_type: Mapped[str] = mapped_column(String(100), default="application/octet-stream")
    size: Mapped[int] = mapped_column(Integer, default=0)
    # Plik w bazie (kolumna "data") (None = za duzy, nie pobrany) albo w magazynie plikow (storage_key); czytaj i zapisuj przez .data (app/storage.py).
    blob: Mapped[bytes | None] = mapped_column("data", LargeBinary, nullable=True)
    storage_key: Mapped[str] = mapped_column(String(120), default="", server_default="")
    # Obrazek osadzony w tresci HTML (<img src="cid:...">, np. kod QR): Content-ID bez nawiasow <>.
    content_id: Mapped[str] = mapped_column(String(300), default="", server_default="")
    # True = wyswietlany w tresci maila, nie na liscie zalacznikow.
    inline: Mapped[bool] = mapped_column(default=False, server_default=sa_false())

    message: Mapped[MailMessage] = relationship(back_populates="attachments")


DELIVERY_KINDS = {"wz": "WZ – wydanie zewnętrzne", "pz": "PZ – przyjęcie zewnętrzne"}


class Delivery(Base):
    """Dokument magazynowy: WZ (wydanie towaru odbiorcy, z podpisem) albo PZ (przyjecie od dostawcy)."""

    __tablename__ = "deliveries"
    __table_args__ = (UniqueConstraint("company_id", "number", name="uq_delivery_number"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    kind: Mapped[str] = mapped_column(String(3), default="wz")  # DELIVERY_KINDS
    status: Mapped[str] = mapped_column(String(10), default="draft")  # draft / issued
    number: Mapped[str | None] = mapped_column(String(60), nullable=True)
    seq: Mapped[int | None] = mapped_column(Integer, nullable=True)
    issue_date: Mapped[dt.date] = mapped_column(Date)
    contractor_id: Mapped[int | None] = mapped_column(ForeignKey("contractors.id", ondelete="SET NULL"), nullable=True)
    prices_gross: Mapped[bool] = mapped_column(default=False)
    total_net: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    total_vat: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    total_gross: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    recipient_name: Mapped[str] = mapped_column(String(300), default="")
    recipient_address: Mapped[str] = mapped_column(Text, default="")
    recipient_country: Mapped[str] = mapped_column(String(2), default="PL", server_default="PL")  # kod kraju (KSeF KodKraju)
    invoice_id: Mapped[int | None] = mapped_column(ForeignKey("invoices.id", ondelete="SET NULL"), nullable=True)
    notes: Mapped[str] = mapped_column(Text, default="")
    # Opis dla nas (jak tytul oferty; w Firmao "nazwa" WZ): kolumna na listach, nie drukuje sie na PDF
    title: Mapped[str] = mapped_column(String(300), default="", server_default="")
    # Kolumna "Zaplacone" na listach WZ: None = automatycznie (ptaszek, gdy faktura do WZ jest wystawiona),
    # True/False = zaznaczone albo odznaczone recznie. Tylko informacja: nie tworzy faktur, wplat ani ruchow magazynu.
    paid_mark: Mapped[bool | None] = mapped_column(nullable=True)
    signed_by: Mapped[str] = mapped_column(String(200), default="")
    signature_png: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    signed_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    source_ref: Mapped[str] = mapped_column(String(120), default="", index=True)  # np. "firmao:123"
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now())
    # Marka (logo) na PDF WZ; NULL = jak dotad, WZ bez logo (app/brands.py).
    brand_id: Mapped[int | None] = mapped_column(ForeignKey("company_brands.id", ondelete="SET NULL"), nullable=True)

    company: Mapped[Company] = relationship()
    contractor: Mapped[Contractor | None] = relationship()
    invoice: Mapped[Invoice | None] = relationship()
    brand: Mapped["CompanyBrand | None"] = relationship()
    items: Mapped[list[DeliveryItem]] = relationship(
        back_populates="delivery", cascade="all, delete-orphan", order_by="DeliveryItem.position"
    )

    @property
    def kind_short(self) -> str:
        return (self.kind or "wz").upper()

    @property
    def display_number(self) -> str:
        return self.number or f"Szkic {self.kind_short} #{self.id}"


class DeliveryItem(Base):
    __tablename__ = "delivery_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    delivery_id: Mapped[int] = mapped_column(ForeignKey("deliveries.id", ondelete="CASCADE"), index=True)
    position: Mapped[int] = mapped_column(Integer, default=1)
    product_id: Mapped[int | None] = mapped_column(ForeignKey("products.id", ondelete="SET NULL"), nullable=True)
    code: Mapped[str] = mapped_column(String(60), default="")
    name: Mapped[str] = mapped_column(String(500))
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 3), default=Decimal("1"))
    unit: Mapped[str] = mapped_column(String(10), default="szt.")
    unit_price: Mapped[Decimal | None] = mapped_column(Money, nullable=True)  # netto albo brutto wg delivery.prices_gross
    vat_rate: Mapped[str] = mapped_column(String(3), default="23")
    net: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    vat: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    gross: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))

    delivery: Mapped[Delivery] = relationship(back_populates="items")
    product: Mapped["Product | None"] = relationship()


# Statusy 1:1 jak w Firmao (slownik offer_status), w tej samej kolejnosci.
OFFER_STATUSES = {"incomplete": "niekompletna", "new": "nowa", "prepared": "przygotowana",
                  "calculating": "w trakcie kalkulacji", "negotiating": "w trakcie negocjacji", "sent": "wysłana",
                  "waiting_pay": "oczekiwanie na wpłatę", "accepted": "zaakceptowana", "ordered": "zamówiona",
                  "in_progress": "w trakcie realizacji", "done": "zrealizowana", "rejected": "odrzucona"}
OFFER_LEGACY = {"cancelled": "anulowana"}  # dawny status Sygnavo, tylko do wyswietlania
OFFER_OPEN = ("incomplete", "new", "prepared", "calculating", "negotiating", "sent")  # czekaja na decyzje klienta
OFFER_WON = ("waiting_pay", "accepted", "ordered", "in_progress", "done")


class Offer(Base):
    """Oferta dla klienta: pozycje z cenami, waznosc, status. Z oferty powstaje faktura albo WZ."""

    __tablename__ = "offers"
    __table_args__ = (UniqueConstraint("company_id", "number", name="uq_offer_number"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), index=True)
    status: Mapped[str] = mapped_column(String(12), default="new")  # OFFER_STATUSES
    number: Mapped[str | None] = mapped_column(String(60), nullable=True)
    seq: Mapped[int | None] = mapped_column(Integer, nullable=True)
    issue_date: Mapped[dt.date] = mapped_column(Date)
    valid_until: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    probability: Mapped[int | None] = mapped_column(Integer, nullable=True)  # szansa w %
    title: Mapped[str] = mapped_column(String(300), default="")  # wewnetrzny tytul (dla zespolu)
    heading: Mapped[str] = mapped_column(String(300), default="", server_default="")  # naglowek na PDF
    contractor_id: Mapped[int | None] = mapped_column(ForeignKey("contractors.id", ondelete="SET NULL"), nullable=True)
    recipient_name: Mapped[str] = mapped_column(String(300), default="")
    recipient_address: Mapped[str] = mapped_column(Text, default="")
    recipient_country: Mapped[str] = mapped_column(String(2), default="PL", server_default="PL")  # kod kraju (KSeF KodKraju)
    contact_person: Mapped[str] = mapped_column(String(200), default="")
    email: Mapped[str] = mapped_column(String(200), default="")
    prices_gross: Mapped[bool] = mapped_column(default=False)
    total_net: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    total_vat: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    total_gross: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    notes: Mapped[str] = mapped_column(Text, default="")  # na PDF dla klienta
    internal_notes: Mapped[str] = mapped_column(Text, default="")  # tylko w programie
    pdf_template: Mapped[str] = mapped_column(String(20), default="katalog", server_default="katalog")  # OFFER_PDF_TEMPLATES
    # Marka (logo) na PDF i w mailach; NULL = logo firmy (app/brands.py).
    brand_id: Mapped[int | None] = mapped_column(ForeignKey("company_brands.id", ondelete="SET NULL"), nullable=True)
    brand: Mapped["CompanyBrand | None"] = relationship()
    # Konto do przelewu na PDF oferty (kopia); "" = konto domyslne firmy.
    bank_account: Mapped[str] = mapped_column(String(40), default="", server_default="")
    bank_name: Mapped[str] = mapped_column(String(100), default="", server_default="")
    invoice_id: Mapped[int | None] = mapped_column(ForeignKey("invoices.id", ondelete="SET NULL"), nullable=True)
    delivery_id: Mapped[int | None] = mapped_column(ForeignKey("deliveries.id", ondelete="SET NULL"), nullable=True)
    sent_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    created_by: Mapped[str] = mapped_column(String(100), default="")
    source_ref: Mapped[str] = mapped_column(String(120), default="", index=True)  # np. "firmao:123"
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now())

    company: Mapped[Company] = relationship()
    contractor: Mapped[Contractor | None] = relationship()
    invoice: Mapped[Invoice | None] = relationship()
    delivery: Mapped[Delivery | None] = relationship()
    items: Mapped[list[OfferItem]] = relationship(
        back_populates="offer", cascade="all, delete-orphan", order_by="OfferItem.position"
    )

    @property
    def display_number(self) -> str:
        return self.number or f"Oferta #{self.id}"

    @property
    def pay_account(self) -> str:
        if self.bank_account:
            return self.bank_account
        return (self.company.bank_account or "") if self.company is not None else ""

    @property
    def pay_bank_name(self) -> str:
        if self.bank_account:
            return self.bank_name or ""
        return (self.company.bank_name or "") if self.company is not None else ""

    @property
    def status_label(self) -> str:
        st = self._status_cfg()
        return st["label"] if st else (OFFER_STATUSES.get(self.status) or OFFER_LEGACY.get(self.status, self.status))

    @property
    def status_class(self) -> str:
        st = self._status_cfg()
        if st:
            return st["color"]
        return "ok" if self.status in OFFER_WON else ("due" if self.status == "rejected" else "")

    @property
    def is_open(self) -> bool:
        st = self._status_cfg()
        return st["group"] == "open" if st else self.status in OFFER_OPEN

    def _status_cfg(self) -> dict | None:
        """Status wg ustawien firmy (nazwa, kolor, grupa); bez sesji: wbudowane."""
        from sqlalchemy.orm import object_session

        from . import offer_statuses

        db = object_session(self)
        return offer_statuses.find(db, self.company_id, self.status) if db is not None and self.company_id else None

    @property
    def days_left(self) -> int | None:
        return (self.valid_until - clock.today_local()).days if self.valid_until else None

    @property
    def expired(self) -> bool:
        return self.is_open and self.valid_until is not None and self.valid_until < clock.today_local()


class OfferItem(Base):
    __tablename__ = "offer_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    offer_id: Mapped[int] = mapped_column(ForeignKey("offers.id", ondelete="CASCADE"), index=True)
    position: Mapped[int] = mapped_column(Integer, default=1)
    product_id: Mapped[int | None] = mapped_column(ForeignKey("products.id", ondelete="SET NULL"), nullable=True)
    code: Mapped[str] = mapped_column(String(60), default="")
    name: Mapped[str] = mapped_column(String(500))
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 3), default=Decimal("1"))
    unit: Mapped[str] = mapped_column(String(10), default="szt.")
    unit_price: Mapped[Decimal | None] = mapped_column(Money, nullable=True)
    vat_rate: Mapped[str] = mapped_column(String(3), default="23")
    net: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    vat: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    gross: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))

    offer: Mapped[Offer] = relationship(back_populates="items")
    product: Mapped["Product | None"] = relationship()


class StockMovement(Base):
    """Ruch magazynowy produktu: WZ (minus), PZ (plus), korekta reczna."""

    __tablename__ = "stock_movements"

    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    delivery_id: Mapped[int | None] = mapped_column(ForeignKey("deliveries.id", ondelete="SET NULL"), nullable=True)
    date: Mapped[dt.date] = mapped_column(Date)
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 3))  # ze znakiem
    note: Mapped[str] = mapped_column(String(200), default="")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now())

    product: Mapped[Product] = relationship()
    delivery: Mapped[Delivery | None] = relationship()


class InvoicePayment(Base):
    """Wplata zapisana recznie (gotowka, przelew spoza wyciagu, wplata czesciowa). Wplaty z banku sa w bank_transactions."""

    __tablename__ = "invoice_payments"

    id: Mapped[int] = mapped_column(primary_key=True)
    invoice_id: Mapped[int] = mapped_column(ForeignKey("invoices.id", ondelete="CASCADE"), index=True)
    date: Mapped[dt.date] = mapped_column(Date)
    amount: Mapped[Decimal] = mapped_column(Money)
    method: Mapped[str] = mapped_column(String(15), default="transfer")  # PAYMENT_METHODS
    note: Mapped[str] = mapped_column(String(200), default="")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now())

    invoice: Mapped[Invoice] = relationship(back_populates="payments")

    @property
    def method_label(self) -> str:
        return PAYMENT_METHODS.get(self.method, self.method)


PURCHASE_STATUSES = {"new": "do weryfikacji", "accepted": "zweryfikowana", "rejected": "odrzucona"}
# Numery zastepcze dla kosztow spoza KSeF (import z Firmao, dodane recznie).
PURCHASE_NON_KSEF_PREFIXES = ("FIRMAO-", "RECZNA-")


class PurchaseInvoice(Base):
    """Faktura kosztowa (firma jest nabywca) pobrana z KSeF. XML jest zrodlem, reszta to wyciag do listy."""

    __tablename__ = "purchase_invoices"
    __table_args__ = (UniqueConstraint("company_id", "ksef_number", name="uq_purchase_ksef"),
                      Index("ix_purchase_company_date", "company_id", "issue_date"))

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    ksef_env: Mapped[str] = mapped_column(String(10), default="")
    ksef_number: Mapped[str] = mapped_column(String(40))
    invoice_number: Mapped[str] = mapped_column(String(256), default="")
    invoice_type: Mapped[str] = mapped_column(String(10), default="")  # Vat, Kor, Zal...
    issue_date: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    stored_at: Mapped[str] = mapped_column(String(40), default="")  # permanentStorageDate z KSeF
    seller_nip: Mapped[str] = mapped_column(String(20), default="")
    seller_name: Mapped[str] = mapped_column(String(512), default="")
    contractor_id: Mapped[int | None] = mapped_column(ForeignKey("contractors.id", ondelete="SET NULL"), nullable=True)
    net: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    vat: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    gross: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    currency: Mapped[str] = mapped_column(String(3), default="PLN")
    due_date: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    bank_account: Mapped[str] = mapped_column(String(40), default="")
    xml: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(10), default="new")  # PURCHASE_STATUSES
    paid_at: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    notes: Mapped[str] = mapped_column(Text, default="")
    source_ref: Mapped[str] = mapped_column(String(120), default="", index=True)  # np. "firmao:123"
    verified_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    verified_by: Mapped[str] = mapped_column(String(60), default="")
    # Biala lista VAT: czy konto do przelewu jest w wykazie sprzedawcy (ok/brak/nievat/blad, "" = nie sprawdzano).
    # wl_request_id to identyfikator zapytania MF: dowod sprawdzenia dla urzedu skarbowego.
    wl_status: Mapped[str] = mapped_column(String(10), default="", server_default="")
    wl_checked_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    wl_request_id: Mapped[str] = mapped_column(String(40), default="", server_default="")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now())

    company: Mapped[Company] = relationship()
    contractor: Mapped[Contractor | None] = relationship()
    files: Mapped[list["PurchaseFile"]] = relationship(
        back_populates="purchase", cascade="all, delete-orphan", order_by="PurchaseFile.id")

    @property
    def status_label(self) -> str:
        return PURCHASE_STATUSES.get(self.status, self.status)

    @property
    def in_ksef(self) -> bool:
        """Prawdziwy numer KSeF (nie zastepczy z importu albo recznego dodania)."""
        return bool(self.ksef_number) and not self.ksef_number.startswith(PURCHASE_NON_KSEF_PREFIXES)

    @property
    def is_manual(self) -> bool:
        return self.ksef_number.startswith("RECZNA-")


class PurchaseFile(StoredFile, Base):
    """Zalacznik faktury kosztowej (skan, PDF od dostawcy) do weryfikacji. Plik w bazie albo w magazynie plikow (app/storage.py)."""

    __tablename__ = "purchase_files"
    STORAGE_KIND = "koszty"

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), index=True)
    purchase_id: Mapped[int] = mapped_column(ForeignKey("purchase_invoices.id", ondelete="CASCADE"), index=True)
    filename: Mapped[str] = mapped_column(String(200), default="")
    content_type: Mapped[str] = mapped_column(String(100), default="application/octet-stream")
    size: Mapped[int] = mapped_column(Integer, default=0)
    # Plik w bazie (kolumna "data") albo w magazynie plikow (storage_key); czytaj i zapisuj przez .data (app/storage.py).
    blob: Mapped[bytes | None] = mapped_column("data", LargeBinary, nullable=True)
    storage_key: Mapped[str] = mapped_column(String(120), default="", server_default="")
    added_by: Mapped[str] = mapped_column(String(60), default="")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now())

    purchase: Mapped[PurchaseInvoice] = relationship(back_populates="files")


TEMPLATE_KINDS = {"invoice": "Wysyłka faktury", "reminder": "Przypomnienie o płatności", "wz": "Wysyłka WZ",
                  "offer": "Wysyłka oferty", "order": "Zamówienie do dostawcy", "recurring": "Faktura cykliczna",
                  "general": "Ogólny", "podpis": "Podpis osoby"}
# Do wyboru w programie: bez "podpis" (wlasciciel 2.12.2026: stopka i podpis tylko w tresci szablonu). "podpis" zostaje
# w TEMPLATE_KINDS dla starych wierszy, dopoki app.mail_footers ich nie przepisze.
TEMPLATE_KINDS_UI = {k: v for k, v in TEMPLATE_KINDS.items() if k != "podpis"}


class EmailTemplate(Base):
    """Szablon maila firmy. Znaczniki {numer}, {kwota} itd. wypelnia program (app/templates_mail.py)."""

    __tablename__ = "email_templates"

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(15), default="general")  # TEMPLATE_KINDS
    name: Mapped[str] = mapped_column(String(120))
    subject: Mapped[str] = mapped_column(String(300), default="")
    body: Mapped[str] = mapped_column(Text, default="")
    # Tresc z grafika (edytor Grafika / HTML); pusta = szablon tekstowy (body). Przy zapisie body = wersja tekstowa.
    body_html: Mapped[str] = mapped_column(Text, default="", server_default="")
    is_default: Mapped[bool] = mapped_column(default=False)  # domyslny dla rodzaju (w obrebie skrzynki)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now())
    # Marka (logo w miejscu {logo}), gdy dokument nie ma wlasnej; NULL = marka skrzynki albo logo firmy.
    brand_id: Mapped[int | None] = mapped_column(ForeignKey("company_brands.id", ondelete="SET NULL"), nullable=True)
    brand: Mapped["CompanyBrand | None"] = relationship()
    # Skrzynka, z ktorej uzywamy szablonu (kilka szablonow na adres, marki sie nie mieszaja); NULL = kazda skrzynka.
    account_id: Mapped[int | None] = mapped_column(ForeignKey("mail_accounts.id", ondelete="SET NULL"), nullable=True)
    account: Mapped["MailAccount | None"] = relationship()
    # Podpis osoby (szablon rodzaju "podpis", np. "Pozdrawiam, Monika Sadowska" + {stopka}) w miejscu {podpis}.
    footer_id: Mapped[int | None] = mapped_column(ForeignKey("email_templates.id", ondelete="SET NULL"), nullable=True)
    footer: Mapped["EmailTemplate | None"] = relationship(remote_side="EmailTemplate.id")

    company: Mapped[Company] = relationship()

    @property
    def kind_label(self) -> str:
        return TEMPLATE_KINDS.get(self.kind, self.kind)


RECURRING_INTERVALS = {1: "co miesiąc", 2: "co 2 miesiące", 3: "co kwartał", 6: "co pół roku", 12: "co rok"}
RECURRING_MODES = {"draft": "tworzy szkic do sprawdzenia", "issue": "wystawia fakturę",
                   "send": "wystawia i wysyła mailem"}


class RecurringInvoice(Base):
    """Faktura cykliczna (abonament, umowa): wzor faktury i harmonogram. app/recurring.py tworzy z niej faktury."""

    __tablename__ = "recurring_invoices"

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    contractor_id: Mapped[int | None] = mapped_column(ForeignKey("contractors.id", ondelete="SET NULL"), nullable=True)
    buyer_name: Mapped[str] = mapped_column(String(300), default="")
    buyer_nip: Mapped[str] = mapped_column(String(20), default="")
    buyer_address: Mapped[str] = mapped_column(Text, default="")
    buyer_country: Mapped[str] = mapped_column(String(2), default="PL", server_default="PL")  # kod kraju (KSeF KodKraju)
    # Odbiorca inny niz nabywca (app/recipient.py): KSeF Podmiot3 z rola recipient_role, na PDF pod nabywca.
    recipient_contractor_id: Mapped[int | None] = mapped_column(ForeignKey("contractors.id", ondelete="SET NULL", name="fk_recurring_recipient_contractor"), nullable=True)
    recipient_name: Mapped[str] = mapped_column(String(300), default="", server_default="")
    recipient_nip: Mapped[str] = mapped_column(String(20), default="", server_default="")
    recipient_address: Mapped[str] = mapped_column(Text, default="", server_default="")
    recipient_country: Mapped[str] = mapped_column(String(2), default="PL", server_default="PL")
    recipient_role: Mapped[str] = mapped_column(String(3), default="", server_default="")
    items_json: Mapped[str] = mapped_column(Text, default="[]")
    prices_gross: Mapped[bool] = mapped_column(default=False)
    payment_method: Mapped[str] = mapped_column(String(15), default="transfer")
    due_days: Mapped[int] = mapped_column(Integer, default=14)
    interval_months: Mapped[int] = mapped_column(Integer, default=1)
    day_of_month: Mapped[int] = mapped_column(Integer, default=1)  # 1-28, 0 = ostatni dzien miesiaca
    next_date: Mapped[dt.date] = mapped_column(Date)
    end_date: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    mode: Mapped[str] = mapped_column(String(10), default="draft")  # RECURRING_MODES
    # status umowy (nowa / aktywna / wygasla, wlasne w ustawieniach); tylko informacja, fakturowanie osobno
    contract_status: Mapped[str] = mapped_column(String(12), default="active", server_default="active")
    email_to: Mapped[str] = mapped_column(String(300), default="")
    template_id: Mapped[int | None] = mapped_column(ForeignKey("email_templates.id", ondelete="SET NULL"), nullable=True)
    notes: Mapped[str] = mapped_column(Text, default="")
    active: Mapped[bool] = mapped_column(default=True)
    last_error: Mapped[str] = mapped_column(Text, default="")
    # Umowa: numer (drukowany na fakturach), daty, adnotacje. active=False = umowa zakonczona.
    number: Mapped[str] = mapped_column(String(60), default="", server_default="")
    signed_date: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    start_date: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    invoicing: Mapped[bool] = mapped_column(default=True, server_default=sa_true())  # faktury cykliczne wlaczone
    mail_account_id: Mapped[int | None] = mapped_column(ForeignKey("mail_accounts.id", ondelete="SET NULL"),
                                                        nullable=True)
    # Marka (logo) na PDF i w mailach; NULL = logo firmy (app/brands.py).
    brand_id: Mapped[int | None] = mapped_column(ForeignKey("company_brands.id", ondelete="SET NULL"), nullable=True)
    brand: Mapped["CompanyBrand | None"] = relationship()
    # Konto na fakturach z umowy; NULL = konto domyslne firmy w dniu wystawienia.
    bank_account_id: Mapped[int | None] = mapped_column(ForeignKey("company_bank_accounts.id", ondelete="SET NULL"),
                                                        nullable=True)
    contract_notes: Mapped[str] = mapped_column(Text, default="", server_default="")  # adnotacje do umowy
    source_ref: Mapped[str] = mapped_column(String(120), default="", server_default="", index=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now())

    company: Mapped[Company] = relationship()
    contractor: Mapped[Contractor | None] = relationship(foreign_keys=[contractor_id])
    mail_account: Mapped["MailAccount | None"] = relationship()

    @property
    def display_number(self) -> str:
        return self.number or f"bez numeru #{self.id}"

    @property
    def status(self) -> str:
        if not self.active:
            return "ended"
        if self.start_date and self.start_date > clock.today_local():
            return "future"
        return "active" if self.invoicing else "no_invoices"

    @property
    def status_label(self) -> str:
        return {"ended": "zakończona", "future": "od " + (f"{self.start_date:%d.%m.%Y}" if self.start_date else ""),
                "active": "wystawia faktury", "no_invoices": "nie wystawia faktur"}[self.status]

    @property
    def contract_status_cfg(self) -> dict | None:
        from sqlalchemy.orm import object_session

        from . import offer_statuses

        db = object_session(self)
        return offer_statuses.find(db, self.company_id, self.contract_status, "contract") \
            if db is not None and self.company_id else None

    @property
    def contract_status_label(self) -> str:
        st = self.contract_status_cfg
        return st["label"] if st else self.contract_status

    @property
    def contract_status_class(self) -> str:
        st = self.contract_status_cfg
        return st["color"] if st else ""

    @property
    def status_hint(self) -> str:
        return {"no_invoices": "Umowa trwa, ale ma wyłączone wystawianie faktur (np. w Firmao była „Nowa” albo nie ma "
                               "pozycji). Zaznacz „Wystawiaj faktury” w umowie, żeby ruszyła.",
                "ended": "Umowa zakończona, faktury już nie powstają.",
                "future": "Umowa zaczyna się później, faktury ruszą od daty startu.",
                "active": "Faktury powstają zgodnie z harmonogramem."}[self.status] + (
            " Do startu Sygnavo tylko szkic: nic się nie wystawia ani nie wysyła." if self.mode == "draft" else "")

    @property
    def interval_label(self) -> str:
        return RECURRING_INTERVALS.get(self.interval_months, f"co {self.interval_months} mies.")

    @property
    def mode_label(self) -> str:
        return RECURRING_MODES.get(self.mode, self.mode)


class Equipment(Base):
    """Sprzet u klienta (kamera, rejestrator, wozek...): numery, gwarancja, lokalizacja, przeglady, historia serwisu."""

    __tablename__ = "equipment"

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), index=True)
    name: Mapped[str] = mapped_column(String(300))
    category: Mapped[str] = mapped_column(String(100), default="")
    inventory_no: Mapped[str] = mapped_column(String(100), default="")
    serial_no: Mapped[str] = mapped_column(String(150), default="", index=True)
    barcode: Mapped[str] = mapped_column(String(100), default="")
    product_id: Mapped[int | None] = mapped_column(ForeignKey("products.id", ondelete="SET NULL"), nullable=True)
    contractor_id: Mapped[int | None] = mapped_column(ForeignKey("contractors.id", ondelete="SET NULL"), nullable=True,
                                                      index=True)
    contact_id: Mapped[int | None] = mapped_column(ForeignKey("contacts.id", ondelete="SET NULL"), nullable=True)
    supplier: Mapped[str] = mapped_column(String(300), default="")
    location: Mapped[str] = mapped_column(String(300), default="")
    purchase_date: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    install_date: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    price: Mapped[Decimal | None] = mapped_column(Money, nullable=True)  # wartosc zakupu netto
    price_gross: Mapped[Decimal | None] = mapped_column(Money, nullable=True)  # wartosc zakupu brutto
    vat_rate: Mapped[str] = mapped_column(String(3), default="23", server_default="23")
    warranty_until: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    warranty_remind_days: Mapped[int] = mapped_column(Integer, default=30)
    service_interval_months: Mapped[int] = mapped_column(Integer, default=0)  # 0 = bez przegladow okresowych
    next_service: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    notes: Mapped[str] = mapped_column(Text, default="")
    active: Mapped[bool] = mapped_column(default=True)
    source_ref: Mapped[str] = mapped_column(String(120), default="", index=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now())

    contractor: Mapped[Contractor | None] = relationship()
    contact: Mapped[Contact | None] = relationship()
    product: Mapped["Product | None"] = relationship()
    services: Mapped[list["ServiceEntry"]] = relationship(back_populates="equipment", cascade="all, delete-orphan",
                                                          order_by="ServiceEntry.date.desc(), ServiceEntry.id.desc()")

    @property
    def value_net(self) -> Decimal | None:
        if self.price is not None:
            return self.price
        if self.price_gross is None:
            return None
        pct = calc.rate_percent(self.vat_rate or "23")
        return calc.money(self.price_gross * 100 / (100 + pct))

    @property
    def value_gross(self) -> Decimal | None:
        """Brutto wpisane albo wyliczone z netto i stawki (np. sprzet z Firmao, gdzie jest tylko jedna cena)."""
        if self.price_gross is not None:
            return self.price_gross
        if self.price is None:
            return None
        return calc.money(self.price * (100 + calc.rate_percent(self.vat_rate or "23")) / 100)

    def warranty_state(self, today: dt.date | None = None) -> str:
        """'' (brak), 'ok', 'soon' (konczy sie w okresie przypomnienia), 'over'."""
        if not self.warranty_until:
            return ""
        today = today or clock.today_local()
        if self.warranty_until < today:
            return "over"
        return "soon" if (self.warranty_until - today).days <= self.warranty_remind_days else "ok"

    def service_state(self, today: dt.date | None = None) -> str:
        if not self.next_service:
            return ""
        today = today or clock.today_local()
        if self.next_service < today:
            return "over"
        return "soon" if (self.next_service - today).days <= 14 else "ok"


SERVICE_KINDS = {"przeglad": "Przegląd", "naprawa": "Naprawa", "montaz": "Montaż", "gwarancja": "Naprawa gwarancyjna",
                 "inne": "Inne"}


class ServiceEntry(Base):
    """Wpis w historii serwisu urzadzenia (przeglad, naprawa...), opcjonalnie z WZ albo faktura."""

    __tablename__ = "service_entries"

    id: Mapped[int] = mapped_column(primary_key=True)
    equipment_id: Mapped[int] = mapped_column(ForeignKey("equipment.id", ondelete="CASCADE"), index=True)
    date: Mapped[dt.date] = mapped_column(Date)
    kind: Mapped[str] = mapped_column(String(15), default="przeglad")
    description: Mapped[str] = mapped_column(Text, default="")
    author: Mapped[str] = mapped_column(String(100), default="")
    delivery_id: Mapped[int | None] = mapped_column(ForeignKey("deliveries.id", ondelete="SET NULL"), nullable=True)
    invoice_id: Mapped[int | None] = mapped_column(ForeignKey("invoices.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now())

    equipment: Mapped[Equipment] = relationship(back_populates="services")
    delivery: Mapped["Delivery | None"] = relationship()
    invoice: Mapped["Invoice | None"] = relationship()

    @property
    def kind_label(self) -> str:
        return SERVICE_KINDS.get(self.kind, self.kind)


TASK_STATUSES = {"todo": "Do zrobienia", "doing": "W trakcie", "done": "Zrobione", "cancelled": "Anulowane"}
TASK_PRIORITIES = {"low": "Niski", "normal": "Normalny", "high": "Wysoki", "urgent": "Pilny"}


class Task(Base):
    """Zadanie (takze zlecenie serwisowe): termin, klient, sprzet, adres, podzadania, licznik czasu."""

    __tablename__ = "tasks"

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), index=True)
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("tasks.id", ondelete="CASCADE"), nullable=True, index=True)
    title: Mapped[str] = mapped_column(String(300))
    description: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(10), default="todo")
    priority: Mapped[str] = mapped_column(String(10), default="normal")
    category: Mapped[str] = mapped_column(String(100), default="")
    contractor_id: Mapped[int | None] = mapped_column(ForeignKey("contractors.id", ondelete="SET NULL"), nullable=True,
                                                      index=True)
    contact_id: Mapped[int | None] = mapped_column(ForeignKey("contacts.id", ondelete="SET NULL"), nullable=True)
    equipment_id: Mapped[int | None] = mapped_column(ForeignKey("equipment.id", ondelete="SET NULL"), nullable=True,
                                                     index=True)
    address: Mapped[str] = mapped_column(String(300), default="")
    start_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True, index=True)
    due_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True, index=True)
    all_day: Mapped[bool] = mapped_column(default=True)
    done_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    assignee: Mapped[str] = mapped_column(String(100), default="")
    minutes_spent: Mapped[int] = mapped_column(Integer, default=0)
    timer_started_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    source_ref: Mapped[str] = mapped_column(String(120), default="", index=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now())

    contractor: Mapped[Contractor | None] = relationship()
    contact: Mapped[Contact | None] = relationship()
    equipment: Mapped[Equipment | None] = relationship()
    parent: Mapped["Task | None"] = relationship(remote_side=[id], back_populates="subtasks")
    subtasks: Mapped[list["Task"]] = relationship(back_populates="parent", cascade="all, delete-orphan",
                                                  order_by="Task.id")

    @property
    def is_open(self) -> bool:
        return self.status in ("todo", "doing")

    @property
    def when(self) -> dt.datetime | None:
        """Data do kalendarza: poczatek, a jak go nie ma, termin."""
        return self.start_at or self.due_at

    def overdue(self, now: dt.datetime | None = None) -> bool:
        if not self.is_open or not self.due_at:
            return False
        now = now or clock.now_local()
        date_only = self.all_day or self.due_at.time() == dt.time(0, 0)
        return self.due_at.date() < now.date() if date_only else self.due_at < now

    @property
    def status_label(self) -> str:
        return TASK_STATUSES.get(self.status, self.status)

    @property
    def priority_label(self) -> str:
        return TASK_PRIORITIES.get(self.priority, self.priority)

    def total_minutes(self, now: dt.datetime | None = None) -> int:
        extra = 0
        if self.timer_started_at:
            extra = int(((now or clock.now_local()) - self.timer_started_at).total_seconds() // 60)
        return (self.minutes_spent or 0) + max(0, extra)


# ---------------------------------------------------------------- wizyty (modul "wizyty", gabinety i salony)

RESOURCE_KINDS = {"person": "Osoba", "room": "Gabinet / urządzenie"}
APPOINTMENT_STATUSES = {"planned": "zaplanowana", "confirmed": "potwierdzona", "done": "odbyta",
                        "no_show": "nieobecność", "cancelled": "odwołana"}
RESOURCE_COLORS = ["#2563eb", "#0d9488", "#d97706", "#db2777", "#7c3aed", "#16a34a", "#dc2626", "#475569"]


class Resource(Base):
    """Osoba z grafiku (kosmetolog, lekarz) albo gabinet/urzadzenie, na ktore umawia sie wizyty."""

    __tablename__ = "resources"

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", name="fk_resources_company"), index=True)
    kind: Mapped[str] = mapped_column(String(10), default="person")
    name: Mapped[str] = mapped_column(String(120))
    color: Mapped[str] = mapped_column(String(9), default="#2563eb")
    # Godziny pracy osoby, JSON {"0": "09:00-17:00", ...} (0 = poniedzialek); brak dnia = wolne.
    hours: Mapped[str] = mapped_column(Text, default="", server_default="")
    active: Mapped[bool] = mapped_column(default=True, server_default=sa_true())
    position: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now())


ABSENCE_KINDS = {"urlop": "urlop", "choroba": "choroba", "szkolenie": "szkolenie", "inne": "nieobecność"}


class ResourceAbsence(Base):
    """Urlop albo inna nieobecnosc osoby z grafiku (od-do, cale dni). Wtedy nie ma jej w wolnych terminach,
    a kalendarz pokazuje „urlop” zamiast godzin pracy."""

    __tablename__ = "resource_absences"

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", name="fk_resource_absences_company"), index=True)
    resource_id: Mapped[int] = mapped_column(
        ForeignKey("resources.id", ondelete="CASCADE", name="fk_resource_absences_resource"), index=True)
    date_from: Mapped[dt.date] = mapped_column(Date)
    date_to: Mapped[dt.date] = mapped_column(Date)
    kind: Mapped[str] = mapped_column(String(12), default="urlop")
    note: Mapped[str] = mapped_column(String(200), default="", server_default="")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now())

    resource: Mapped[Resource] = relationship()

    @property
    def kind_label(self) -> str:
        return ABSENCE_KINDS.get(self.kind, self.kind)


APPT_MSG_TRIGGERS = {"before": "przed wizytą", "after": "po wizycie", "booked": "po umówieniu wizyty"}
APPT_MSG_CHANNELS = {"email": "e-mail", "sms": "SMS"}


class AppointmentMessageRule(Base):
    """Automatyczna wiadomosc do klientki (Recepcja → Wiadomosci): kanal, kiedy, komu, tresc, wl./wyl.
    Wlasciciel 2026-12-05: przypomnienie, podziekowanie za wizyte itp.; salon sam edytuje tresc i zasady."""

    __tablename__ = "appointment_message_rules"

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", name="fk_appt_msg_rules_company"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    channel: Mapped[str] = mapped_column(String(5), default="email")
    trigger: Mapped[str] = mapped_column(String(10), default="before")
    hours: Mapped[int] = mapped_column(Integer, default=24, server_default="24")
    staff_id: Mapped[int | None] = mapped_column(
        ForeignKey("resources.id", ondelete="SET NULL", name="fk_appt_msg_rules_staff"), nullable=True)
    product_id: Mapped[int | None] = mapped_column(
        ForeignKey("products.id", ondelete="SET NULL", name="fk_appt_msg_rules_product"), nullable=True)
    account_id: Mapped[int | None] = mapped_column(
        ForeignKey("mail_accounts.id", ondelete="SET NULL", name="fk_appt_msg_rules_account"), nullable=True)
    subject: Mapped[str] = mapped_column(String(200), default="", server_default="")
    body: Mapped[str] = mapped_column(Text, default="")
    active: Mapped[bool] = mapped_column(default=False, server_default=sa_false())
    # Od kiedy wlaczona (czas polski): wiadomosci „po wizycie” i „po umowieniu” nie ida do wizyt sprzed wlaczenia.
    active_since: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    since_appointment_id: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    position: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now())

    staff: Mapped["Resource | None"] = relationship()
    product: Mapped["Product | None"] = relationship()
    account: Mapped["MailAccount | None"] = relationship()


class AppointmentMessage(Base):
    """Wyslana (albo pominieta) automatyczna wiadomosc: jedna na zasade i wizyte, wiec nic nie wychodzi dwa razy."""

    __tablename__ = "appointment_messages"
    __table_args__ = (UniqueConstraint("rule_id", "appointment_id", name="uq_appt_messages_rule_appt"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", name="fk_appt_messages_company"), index=True)
    rule_id: Mapped[int] = mapped_column(
        ForeignKey("appointment_message_rules.id", ondelete="CASCADE", name="fk_appt_messages_rule"), index=True)
    appointment_id: Mapped[int] = mapped_column(
        ForeignKey("appointments.id", ondelete="CASCADE", name="fk_appt_messages_appointment"), index=True)
    channel: Mapped[str] = mapped_column(String(5))
    recipient: Mapped[str] = mapped_column(String(200), default="")
    status: Mapped[str] = mapped_column(String(10), default="sent")  # sent / error / skipped
    error: Mapped[str] = mapped_column(String(300), default="", server_default="")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime)

    rule: Mapped[AppointmentMessageRule] = relationship()
    appointment: Mapped["Appointment"] = relationship()


class Appointment(Base):
    """Wizyta klienta: kiedy, u kogo, w jakim gabinecie, jakie uslugi. Z odbytej wizyty powstaje faktura."""

    __tablename__ = "appointments"
    __table_args__ = (Index("ix_appointments_company_start", "company_id", "start_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", name="fk_appointments_company"), index=True)
    contractor_id: Mapped[int | None] = mapped_column(
        ForeignKey("contractors.id", ondelete="SET NULL", name="fk_appointments_contractor"), nullable=True, index=True)
    staff_id: Mapped[int | None] = mapped_column(
        ForeignKey("resources.id", ondelete="SET NULL", name="fk_appointments_staff"), nullable=True, index=True)
    room_id: Mapped[int | None] = mapped_column(
        ForeignKey("resources.id", ondelete="SET NULL", name="fk_appointments_room"), nullable=True, index=True)
    start_at: Mapped[dt.datetime] = mapped_column(DateTime)
    end_at: Mapped[dt.datetime] = mapped_column(DateTime)
    status: Mapped[str] = mapped_column(String(10), default="planned")
    notes: Mapped[str] = mapped_column(Text, default="")
    invoice_id: Mapped[int | None] = mapped_column(
        ForeignKey("invoices.id", ondelete="SET NULL", name="fk_appointments_invoice"), nullable=True)
    created_by: Mapped[str] = mapped_column(String(100), default="")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now())

    contractor: Mapped[Contractor | None] = relationship()
    staff: Mapped[Resource | None] = relationship(foreign_keys=[staff_id])
    room: Mapped[Resource | None] = relationship(foreign_keys=[room_id])
    invoice: Mapped["Invoice | None"] = relationship()
    items: Mapped[list["AppointmentItem"]] = relationship(back_populates="appointment", cascade="all, delete-orphan",
                                                          order_by="AppointmentItem.position")

    @property
    def status_label(self) -> str:
        return APPOINTMENT_STATUSES.get(self.status, self.status)

    @property
    def minutes(self) -> int:
        return int((self.end_at - self.start_at).total_seconds() // 60)

    @property
    def title(self) -> str:
        return ", ".join(i.name for i in self.items) or "Wizyta"

    @property
    def total_gross(self) -> Decimal:
        return sum((i.price_gross or Decimal("0")) * (i.quantity or 1) for i in self.items) or Decimal("0")


class AppointmentItem(Base):
    """Usluga (albo sprzedany przy wizycie produkt) na wizycie; cena brutto jak w kasie salonu."""

    __tablename__ = "appointment_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    appointment_id: Mapped[int] = mapped_column(ForeignKey("appointments.id", ondelete="CASCADE"), index=True)
    position: Mapped[int] = mapped_column(Integer, default=1)
    product_id: Mapped[int | None] = mapped_column(ForeignKey("products.id", ondelete="SET NULL"), nullable=True)
    name: Mapped[str] = mapped_column(String(300))
    quantity: Mapped[int] = mapped_column(Integer, default=1)
    price_gross: Mapped[Decimal | None] = mapped_column(Money, nullable=True)
    vat_rate: Mapped[str] = mapped_column(String(3), default="23")
    minutes: Mapped[int] = mapped_column(Integer, default=0)

    appointment: Mapped[Appointment] = relationship(back_populates="items")
    product: Mapped["Product | None"] = relationship()


# ---------------------------------------------------------------- zamowienia

ORDER_STATUSES = {"new": "nowe", "sent": "wysłane", "confirmed": "potwierdzone", "in_progress": "w realizacji", "waiting": "czeka na towar",
                  "ready": "gotowe do wydania", "done": "zrealizowane", "cancelled": "anulowane"}
ORDER_DIRECTIONS = {"sale": "od klienta", "purchase": "do dostawcy"}


class Order(Base):
    """Zamowienie od klienta (albo do dostawcy): pozycje, termin realizacji, status. Z niego faktura i WZ."""

    __tablename__ = "orders"
    __table_args__ = (UniqueConstraint("company_id", "number", name="uq_order_number"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), index=True)
    direction: Mapped[str] = mapped_column(String(10), default="sale")  # ORDER_DIRECTIONS
    status: Mapped[str] = mapped_column(String(12), default="new")  # statusy w offer_statuses (kind "order")
    number: Mapped[str | None] = mapped_column(String(60), nullable=True)
    seq: Mapped[int | None] = mapped_column(Integer, nullable=True)
    issue_date: Mapped[dt.date] = mapped_column(Date)
    due_date: Mapped[dt.date | None] = mapped_column(Date, nullable=True)  # termin realizacji
    title: Mapped[str] = mapped_column(String(300), default="")
    contractor_id: Mapped[int | None] = mapped_column(ForeignKey("contractors.id", ondelete="SET NULL"), nullable=True)
    recipient_name: Mapped[str] = mapped_column(String(300), default="")
    recipient_address: Mapped[str] = mapped_column(Text, default="")
    recipient_country: Mapped[str] = mapped_column(String(2), default="PL", server_default="PL")  # kod kraju (KSeF KodKraju)
    contact_person: Mapped[str] = mapped_column(String(200), default="")
    email: Mapped[str] = mapped_column(String(200), default="")
    phone: Mapped[str] = mapped_column(String(40), default="")
    customer_ref: Mapped[str] = mapped_column(String(100), default="")  # numer zamowienia klienta
    prices_gross: Mapped[bool] = mapped_column(default=False)
    total_net: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    total_vat: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    total_gross: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    notes: Mapped[str] = mapped_column(Text, default="")
    internal_notes: Mapped[str] = mapped_column(Text, default="")
    offer_id: Mapped[int | None] = mapped_column(ForeignKey("offers.id", ondelete="SET NULL"), nullable=True)
    invoice_id: Mapped[int | None] = mapped_column(ForeignKey("invoices.id", ondelete="SET NULL"), nullable=True)
    delivery_id: Mapped[int | None] = mapped_column(ForeignKey("deliveries.id", ondelete="SET NULL"), nullable=True)
    created_by: Mapped[str] = mapped_column(String(100), default="")
    source_ref: Mapped[str] = mapped_column(String(120), default="", index=True)
    # Zamowienia ze sklepu / Allegro (puste dla recznych): kanal, status u zrodla, platnosc, dostawa.
    channel: Mapped[str] = mapped_column(String(20), default="")  # ORDER_CHANNELS
    integration_id: Mapped[int | None] = mapped_column(ForeignKey("integrations.id", ondelete="SET NULL"),
                                                       nullable=True)
    external_status: Mapped[str] = mapped_column(String(60), default="")
    payment_status: Mapped[str] = mapped_column(String(20), default="")  # PAYMENT_STATUSES
    shipping_method: Mapped[str] = mapped_column(String(200), default="")
    pickup_point: Mapped[str] = mapped_column(String(300), default="")
    delivery_address: Mapped[str] = mapped_column(Text, default="")
    buyer_tax_id: Mapped[str] = mapped_column(String(30), default="")
    invoice_requested: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now())

    # Marka (logo) na PDF i w mailach; NULL = logo firmy (app/brands.py).
    brand_id: Mapped[int | None] = mapped_column(ForeignKey("company_brands.id", ondelete="SET NULL"), nullable=True)
    brand: Mapped["CompanyBrand | None"] = relationship()
    company: Mapped[Company] = relationship()
    contractor: Mapped[Contractor | None] = relationship()
    offer: Mapped[Offer | None] = relationship()
    invoice: Mapped[Invoice | None] = relationship()
    delivery: Mapped[Delivery | None] = relationship()
    items: Mapped[list[OrderItem]] = relationship(
        back_populates="order", cascade="all, delete-orphan", order_by="OrderItem.position"
    )
    shipments: Mapped[list["Shipment"]] = relationship(back_populates="order", order_by="Shipment.id")

    @property
    def channel_label(self) -> str:
        return ORDER_CHANNELS.get(self.channel, self.channel)

    @property
    def payment_label(self) -> str:
        return PAYMENT_STATUSES.get(self.payment_status, self.payment_status)

    @property
    def display_number(self) -> str:
        return self.number or f"Zamówienie #{self.id}"

    def _status_cfg(self) -> dict | None:
        from sqlalchemy.orm import object_session

        from . import offer_statuses
        db = object_session(self)
        return offer_statuses.find(db, self.company_id, self.status, "order") if db is not None else None

    @property
    def status_label(self) -> str:
        st = self._status_cfg()
        return st["label"] if st else ORDER_STATUSES.get(self.status, self.status)

    @property
    def status_class(self) -> str:
        st = self._status_cfg()
        return st["color"] if st else ""

    @property
    def is_open(self) -> bool:
        st = self._status_cfg()
        return (st["group"] == "open") if st else self.status not in ("done", "cancelled")

    @property
    def overdue(self) -> bool:
        return self.is_open and self.due_date is not None and self.due_date < clock.today_local()

    @property
    def direction_label(self) -> str:
        return ORDER_DIRECTIONS.get(self.direction, self.direction)


class OrderItem(Base):
    __tablename__ = "order_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), index=True)
    position: Mapped[int] = mapped_column(Integer, default=1)
    product_id: Mapped[int | None] = mapped_column(ForeignKey("products.id", ondelete="SET NULL"), nullable=True)
    code: Mapped[str] = mapped_column(String(60), default="")
    name: Mapped[str] = mapped_column(String(500))
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 3), default=Decimal("1"))
    unit: Mapped[str] = mapped_column(String(10), default="szt.")
    unit_price: Mapped[Decimal | None] = mapped_column(Money, nullable=True)
    vat_rate: Mapped[str] = mapped_column(String(3), default="23")
    net: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    vat: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    gross: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))

    order: Mapped[Order] = relationship(back_populates="items")
    product: Mapped["Product | None"] = relationship()


# ---------------------------------------------------------------- polaczenia telefoniczne

CALL_DIRECTIONS = {"in": "przychodzące", "out": "wychodzące", "internal": "wewnętrzne"}
CALL_STATUSES = {"answered": "odebrane", "missed": "nieodebrane", "busy": "zajęte", "failed": "nieudane",
                 "cancelled": "przerwane", "other": "inne"}


class PhoneCall(Base):
    """Polaczenie telefoniczne (historia z Firmao, potem z centrali). Laczone z klientem po numerze telefonu."""

    __tablename__ = "phone_calls"

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), index=True)
    direction: Mapped[str] = mapped_column(String(10), default="in")  # CALL_DIRECTIONS
    status: Mapped[str] = mapped_column(String(10), default="answered")  # CALL_STATUSES
    started_at: Mapped[dt.datetime] = mapped_column(DateTime, index=True)
    seconds: Mapped[int] = mapped_column(Integer, default=0)
    phone: Mapped[str] = mapped_column(String(40), default="", index=True)  # numer rozmowcy (same cyfry)
    user_label: Mapped[str] = mapped_column(String(100), default="")  # kto prowadzil rozmowe
    contractor_id: Mapped[int | None] = mapped_column(ForeignKey("contractors.id", ondelete="SET NULL"), nullable=True,
                                                      index=True)
    contact_id: Mapped[int | None] = mapped_column(ForeignKey("contacts.id", ondelete="SET NULL"), nullable=True)
    task_id: Mapped[int | None] = mapped_column(ForeignKey("tasks.id", ondelete="SET NULL"), nullable=True)
    note: Mapped[str] = mapped_column(Text, default="")
    done: Mapped[bool] = mapped_column(default=False)
    source_ref: Mapped[str] = mapped_column(String(120), default="", index=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now())

    contractor: Mapped[Contractor | None] = relationship()
    contact: Mapped[Contact | None] = relationship()
    task: Mapped[Task | None] = relationship()

    @property
    def direction_label(self) -> str:
        return CALL_DIRECTIONS.get(self.direction, self.direction)

    @property
    def status_label(self) -> str:
        return CALL_STATUSES.get(self.status, self.status)

    @property
    def duration(self) -> str:
        m, s = divmod(int(self.seconds or 0), 60)
        return f"{m}:{s:02d}" if m < 60 else f"{m // 60}:{m % 60:02d}:{s:02d}"


class Organisation(Base):
    """Klient abonamentu (najemca). Ma swoje firmy i swoich uzytkownikow; nie widzi danych innych organizacji."""

    __tablename__ = "organisations"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    plan: Mapped[str] = mapped_column(String(30), default="wewnetrzny", server_default="wewnetrzny")
    status: Mapped[str] = mapped_column(String(20), default="active", server_default="active")  # active / blocked
    # Funkcje w fazie wczesnej wlaczone tej organizacji (app/features.py), klucze oddzielone przecinkami.
    features: Mapped[str] = mapped_column(Text, default="", server_default="")
    # Samodzielna rejestracja (app/signup.py): do trial_ends_at organizacja ma wszystkie moduly najwyzszego
    # planu; potem plan z kolumny `plan` (po rejestracji "start", po oplaceniu wybrany plan).
    trial_ends_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    chosen_plan: Mapped[str] = mapped_column(String(30), default="", server_default="")  # plan wybrany przy rejestracji
    billing_period: Mapped[str] = mapped_column(String(10), default="", server_default="")  # miesiac / rok
    terms_accepted_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    # Zaakceptowana wersja Regulaminu i Umowy powierzenia (config.TERMS_VERSION) i kto ja zaakceptowal (e-mail).
    terms_version: Mapped[str] = mapped_column(String(40), default="", server_default="")
    terms_accepted_by: Mapped[str] = mapped_column(String(200), default="", server_default="")
    # Wyslane przypomnienia o koncu okresu probnego (dni przed koncem, np. "7,1").
    trial_reminded: Mapped[str] = mapped_column(String(20), default="", server_default="")
    # Do kiedy oplacony jest plan (zmiana planu w Ustawienia -> Plan i platnosc, app/plan_change.py).
    paid_until: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    # Miejsce na dane (app/quota.py): dokupione GB (pakiety), do kiedy oplacone, ostatni pomiar zajetosci
    # (bajty, liczony co godzine i po wgraniu pliku) i ostatnie wyslane ostrzezenie (0 / 80 / 100 %).
    storage_extra_gb: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    storage_extra_until: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    # Dodatkowe odczyty AI kosztow ze zdjecia na miesiac (app/koszty_ai.py), ponad limit planu. Ustawia Panel Sygnavo.
    ocr_extra_reads: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    storage_used: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    storage_checked_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    storage_alert: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now())


class Signup(Base):
    """Zgloszenie rejestracji nowej firmy, czeka na klikniecie linku z e-maila. Po potwierdzeniu powstaje
    organizacja; niepotwierdzone usuwamy po 7 dniach. Haslo tylko jako skrot, token tylko jako SHA-256."""

    __tablename__ = "signups"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(200), index=True)
    nonce: Mapped[str] = mapped_column(String(64), unique=True)  # link = id.nonce.podpis HMAC (SECRET_KEY)
    data_json: Mapped[str] = mapped_column(Text, default="{}")  # dane firmy, imie, plan, okres
    password_hash: Mapped[str] = mapped_column(String(200))
    mail_pending: Mapped[bool] = mapped_column(default=True, server_default=sa_true())
    expires_at: Mapped[dt.datetime] = mapped_column(DateTime)
    confirmed_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    organisation_id: Mapped[int | None] = mapped_column(ForeignKey("organisations.id"), nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now())


class SygnavoNotice(Base):
    """Mail do wlasciciela Sygnavo o kliencie (nowa firma, zmiana planu, koniec okresu probnego), czeka na wysylke
    w zadaniu w tle (app/owner_notify.py). org_ref to tylko numer organizacji klienta (bez klucza obcego), wiec
    wpis zostaje w historii takze po usunieciu firmy testowej."""

    __tablename__ = "sygnavo_notices"

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(20))
    subject: Mapped[str] = mapped_column(String(300))
    body: Mapped[str] = mapped_column(Text, default="")
    org_ref: Mapped[int | None] = mapped_column(Integer, nullable=True)
    sent_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True, index=True)
    error: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now())


class SygnavoTemplate(Base):
    """Wzor maila Sygnavo do klientow abonamentu (Panel Sygnavo -> Maile). key = wzor systemowy
    (app/sygnavo_mails.py SYSTEM; wiersz nadpisuje domyslna tresc), NULL = wlasny szablon operatora."""

    __tablename__ = "sygnavo_templates"

    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str | None] = mapped_column(String(30), nullable=True, unique=True)
    name: Mapped[str] = mapped_column(String(120), default="")
    subject: Mapped[str] = mapped_column(String(300), default="")
    body: Mapped[str] = mapped_column(Text, default="")
    body_html: Mapped[str] = mapped_column(Text, default="")
    approve: Mapped[bool] = mapped_column(default=False)  # wysylka dopiero po zatwierdzeniu operatora
    updated_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now())


class SygnavoMail(Base):
    """Mail Sygnavo do klienta abonamentu: czeka na zatwierdzenie, w kolejce, wyslany albo odrzucony.
    Dane operatora (nie klienta): bez organisation_id, org_ref tylko do opisu i sprzatania."""

    __tablename__ = "sygnavo_mails"

    id: Mapped[int] = mapped_column(primary_key=True)
    org_ref: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    kind: Mapped[str] = mapped_column(String(30), default="")
    to_email: Mapped[str] = mapped_column(String(500), default="")
    subject: Mapped[str] = mapped_column(String(300), default="")
    body: Mapped[str] = mapped_column(Text, default="")
    body_html: Mapped[str] = mapped_column(Text, default="")
    invoice_ref: Mapped[int | None] = mapped_column(Integer, nullable=True)  # PDF faktury w zalaczniku
    status: Mapped[str] = mapped_column(String(15), default="czeka", index=True)  # MAIL_STATES
    error: Mapped[str] = mapped_column(Text, default="")
    approved_by: Mapped[str] = mapped_column(String(200), default="")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now())
    sent_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)


class RateHit(Base):
    """Licznik prob dla limitow (rejestracja, sprawdzanie NIP-u bez logowania). Klucz zawiera skrot IP,
    nie samo IP. Wpisy starsze niz 2 dni usuwa zadanie w tle."""

    __tablename__ = "rate_hits"
    __table_args__ = (Index("ix_rate_hits_key_at", "key", "at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(100))
    at: Mapped[dt.datetime] = mapped_column(DateTime)


class User(Base):
    """Osoba logujaca sie do programu. Rola decyduje, ktore czesci programu widzi (app/users.py ROLES)."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    organisation_id: Mapped[int] = mapped_column(ForeignKey("organisations.id"), index=True)
    login: Mapped[str] = mapped_column(String(80), unique=True)  # zawsze male litery
    name: Mapped[str] = mapped_column(String(200), default="")
    email: Mapped[str] = mapped_column(String(200), default="")
    role: Mapped[str] = mapped_column(String(20), default="handlowiec")
    password_hash: Mapped[str] = mapped_column(String(200))
    active: Mapped[bool] = mapped_column(default=True, server_default=sa_true())
    must_change_password: Mapped[bool] = mapped_column(default=False, server_default=sa_false())
    # Weryfikacja dwuetapowa (TOTP): sekret zaszyfrowany secretboxem; pusty = wylaczona.
    totp_secret_enc: Mapped[str] = mapped_column(Text, default="", server_default="")
    # Odzyskiwanie dostepu (app/recovery.py): kody zapasowe 2FA (JSON ze skrotami, nigdy jawne kody),
    # zapasowy e-mail i jednorazowy link "Nie pamietam hasla" (tylko nonce; sam link liczymy z SECRET_KEY).
    recovery_email: Mapped[str] = mapped_column(String(200), default="", server_default="")
    recovery_codes: Mapped[str] = mapped_column(Text, default="", server_default="")
    reset_nonce: Mapped[str] = mapped_column(String(64), default="", server_default="")
    reset_expires: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    reset_requested_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    reset_mail_pending: Mapped[bool] = mapped_column(default=False, server_default=sa_false())
    # Powiadomienie do wyslania (e-mail): ktos inny zmienil dostep do konta (haslo, 2FA). Puste = brak.
    account_notice: Mapped[str] = mapped_column(Text, default="", server_default="")
    failed_logins: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    locked_until: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    last_login_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now())


class AssistantMessage(Base):
    """Pytanie do asystenta AI (okienko Pomoc) i odpowiedz: do oceny jakosci, uzupelniania bazy wiedzy i kosztow."""

    __tablename__ = "assistant_messages"
    __table_args__ = (Index("ix_assistant_messages_org_created", "organisation_id", "created_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    organisation_id: Mapped[int] = mapped_column(ForeignKey("organisations.id"))
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), index=True)
    user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    page: Mapped[str] = mapped_column(String(200), default="")
    question: Mapped[str] = mapped_column(Text, default="")
    answer: Mapped[str] = mapped_column(Text, default="")
    model: Mapped[str] = mapped_column(String(60), default="")
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cache_read_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cache_write_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(10, 6), default=Decimal("0"))
    rating: Mapped[int] = mapped_column(Integer, default=0)  # 1 pomoglo, -1 nie pomoglo, 0 bez oceny
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now())


class AiTextFix(Base):
    """Jedna poprawka tekstu maila przez AI (przycisk „Popraw tekst”): do limitu miesiecznego i kosztow.
    Tresci maila NIE zapisujemy, tylko dlugosc, zuzycie i koszt."""

    __tablename__ = "ai_text_fixes"
    __table_args__ = (Index("ix_ai_text_fixes_user_created", "user_id", "created_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    organisation_id: Mapped[int] = mapped_column(ForeignKey("organisations.id"), index=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), index=True)
    user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    model: Mapped[str] = mapped_column(String(60), default="")
    chars_in: Mapped[int] = mapped_column(Integer, default=0)
    chars_out: Mapped[int] = mapped_column(Integer, default=0)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(10, 6), default=Decimal("0"))
    ok: Mapped[bool] = mapped_column(default=True, server_default=sa_true())
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now())


class AiCostRead(Base):
    """Jeden odczyt zdjecia/PDF kosztu przez AI (app/koszty_ai.py): do limitu miesiecznego firmy i kosztow.
    Tresci dokumentu ani pliku NIE zapisujemy, tylko rozmiar, zuzycie i koszt."""

    __tablename__ = "ai_cost_reads"
    __table_args__ = (Index("ix_ai_cost_reads_org_created", "organisation_id", "created_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    organisation_id: Mapped[int] = mapped_column(ForeignKey("organisations.id"), index=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), index=True)
    user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    model: Mapped[str] = mapped_column(String(60), default="")
    kind: Mapped[str] = mapped_column(String(20), default="")
    file_bytes: Mapped[int] = mapped_column(Integer, default=0)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(10, 6), default=Decimal("0"))
    ok: Mapped[bool] = mapped_column(default=True, server_default=sa_true())
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now())


# ---------------------------------------------------------------- integracje (sklep, Allegro, kurierzy)

ORDER_CHANNELS = {"": "ręcznie", "shopify": "sklep", "allegro": "Allegro"}
PAYMENT_STATUSES = {"": "", "paid": "opłacone", "unpaid": "nieopłacone", "partial": "częściowo", "refunded": "zwrot",
                    "cod": "za pobraniem"}
INTEGRATION_KINDS = {"shopify": "Sklep Shopify", "allegro": "Allegro", "apaczka": "Apaczka (kurierzy)",
                     "meta_leads": "Formularze z reklam FB/IG"}
# SMS to tez wiersz tabeli integrations (kind="sms"), ale ma wlasna strone /ustawienia/sms (modul "sms",
# dostepny w tanszych planach niz Integracje).
SMS_KIND_LABEL = "SMS"
# Operatorzy platnosci online (ustawienia w /ustawienia/platnosci, nie na liscie integracji).
PAYMENT_PROVIDERS = {"payu": "PayU (BLIK, szybki przelew, karta)"}
INTEGRATION_STATES = {"new": "do konfiguracji", "active": "działa", "error": "błąd", "off": "wyłączona"}


class Integration(Base):
    """Polaczenie firmy z zewnetrznym serwisem. Wlasciciel: firma. Sekrety (tokeny, klucze) tylko w `secret`,
    zaszyfrowane (secretbox, JSON). `settings_json` to jawne ustawienia (adres sklepu, domyslne wymiary paczki)."""

    __tablename__ = "integrations"

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), index=True)
    kind: Mapped[str] = mapped_column(String(20))  # INTEGRATION_KINDS
    name: Mapped[str] = mapped_column(String(120), default="")
    state: Mapped[str] = mapped_column(String(10), default="new")  # INTEGRATION_STATES
    settings_json: Mapped[str] = mapped_column(Text, default="{}")
    secret: Mapped[str] = mapped_column(Text, default="")
    auth_state: Mapped[str] = mapped_column(String(64), default="")  # OAuth state w trakcie podlaczania
    cursor: Mapped[str] = mapped_column(String(60), default="")  # od kiedy pobierac zmiany (ISO, UTC)
    last_sync: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    last_error: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[str] = mapped_column(String(100), default="")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now())

    company: Mapped[Company] = relationship()

    @property
    def settings(self) -> dict:
        import json
        try:
            v = json.loads(self.settings_json or "{}")
        except ValueError:
            return {}
        return v if isinstance(v, dict) else {}

    @settings.setter
    def settings(self, value: dict) -> None:
        import json
        self.settings_json = json.dumps(value or {}, ensure_ascii=False)

    @property
    def kind_label(self) -> str:
        return SMS_KIND_LABEL if self.kind == "sms" else INTEGRATION_KINDS.get(self.kind, self.kind)

    @property
    def state_label(self) -> str:
        return INTEGRATION_STATES.get(self.state, self.state)


class ProductLink(Base):
    """Powiazanie produktu z magazynu z ofertą Allegro / wariantem w sklepie (kod i nazwa po obu stronach)."""

    __tablename__ = "product_links"
    __table_args__ = (UniqueConstraint("integration_id", "external_id", name="uq_product_link"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), index=True)
    integration_id: Mapped[int] = mapped_column(ForeignKey("integrations.id", ondelete="CASCADE"), index=True)
    product_id: Mapped[int | None] = mapped_column(ForeignKey("products.id", ondelete="SET NULL"), nullable=True,
                                                   index=True)
    external_id: Mapped[str] = mapped_column(String(80))
    external_sku: Mapped[str] = mapped_column(String(120), default="")  # sygnatura Allegro / SKU w sklepie
    external_name: Mapped[str] = mapped_column(String(300), default="")
    external_stock: Mapped[Decimal | None] = mapped_column(Numeric(12, 3), nullable=True)
    external_price: Mapped[Decimal | None] = mapped_column(Money, nullable=True)  # brutto
    external_status: Mapped[str] = mapped_column(String(20), default="")
    updated_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())

    product: Mapped[Product | None] = relationship()


SHIPMENT_STATES = {"draft": "szkic", "ordered": "zamówiona", "in_transit": "w drodze", "delivered": "doręczona",
                   "problem": "problem", "cancelled": "anulowana"}


class Shipment(Base):
    """Przesylka do zamowienia zamowiona u posrednika kurierskiego (Apaczka). Etykieta PDF w bazie."""

    __tablename__ = "shipments"

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), index=True)
    order_id: Mapped[int | None] = mapped_column(ForeignKey("orders.id", ondelete="SET NULL"), nullable=True,
                                                 index=True)
    integration_id: Mapped[int | None] = mapped_column(ForeignKey("integrations.id", ondelete="SET NULL"),
                                                       nullable=True)
    provider: Mapped[str] = mapped_column(String(20), default="apaczka")
    service_id: Mapped[str] = mapped_column(String(20), default="")
    service_name: Mapped[str] = mapped_column(String(120), default="")
    external_id: Mapped[str] = mapped_column(String(60), default="")
    waybill: Mapped[str] = mapped_column(String(80), default="", index=True)
    tracking_url: Mapped[str] = mapped_column(String(300), default="")
    state: Mapped[str] = mapped_column(String(12), default="draft")  # SHIPMENT_STATES
    status_text: Mapped[str] = mapped_column(String(200), default="")
    receiver_json: Mapped[str] = mapped_column(Text, default="{}")
    parcel_json: Mapped[str] = mapped_column(Text, default="{}")
    cod_amount: Mapped[Decimal | None] = mapped_column(Money, nullable=True)
    price_gross: Mapped[Decimal | None] = mapped_column(Money, nullable=True)
    label: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    last_error: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[str] = mapped_column(String(100), default="")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())

    order: Mapped[Order | None] = relationship(back_populates="shipments")

    @property
    def state_label(self) -> str:
        return SHIPMENT_STATES.get(self.state, self.state)


class NipRegistry(Base):
    """Publiczne dane o NIP z GUS (REGON) i bialej listy VAT (MF), wspolne dla wszystkich organizacji.

    To nie sa dane klienta, tylko kopia rejestrow panstwowych (jak slownik), dlatego bez organisation_id.
    Sluzy jako pamiec podreczna: MF pozwala na 100 wyszukiwan dziennie z jednego adresu IP.
    """

    __tablename__ = "nip_registry"

    nip: Mapped[str] = mapped_column(String(10), primary_key=True)
    wl_json: Mapped[str] = mapped_column(Text, default="", server_default="")
    wl_status: Mapped[str] = mapped_column(String(20), default="", server_default="")  # Czynny/Zwolniony/brak
    wl_request_id: Mapped[str] = mapped_column(String(40), default="", server_default="")
    wl_checked_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    gus_json: Mapped[str] = mapped_column(Text, default="", server_default="")
    gus_checked_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)


class PushSubscription(Base):
    """Urzadzenie (telefon, komputer), na ktore uzytkownik chce dostawac powiadomienia.

    kind="webpush": przegladarka/aplikacja z ekranu poczatkowego (Web Push, VAPID). Przyszla aplikacja
    mobilna dopisze tu swoje urzadzenia (np. kind="apns"/"fcm") bez zmiany reszty modulu.
    """

    __tablename__ = "push_subscriptions"

    id: Mapped[int] = mapped_column(primary_key=True)
    organisation_id: Mapped[int] = mapped_column(ForeignKey("organisations.id"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    kind: Mapped[str] = mapped_column(String(10), default="webpush", server_default="webpush")
    endpoint: Mapped[str] = mapped_column(String(1000))
    endpoint_hash: Mapped[str] = mapped_column(String(64), unique=True)
    p256dh: Mapped[str] = mapped_column(String(200), default="")
    auth: Mapped[str] = mapped_column(String(100), default="")
    device: Mapped[str] = mapped_column(String(120), default="")  # opis dla uzytkownika, np. "iPhone"
    failures: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    last_ok_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now())


class NotificationPref(Base):
    """Wybor uzytkownika: czy chce powiadomienie danego rodzaju z danej firmy. Brak wiersza = domyslnie tak."""

    __tablename__ = "notification_prefs"
    __table_args__ = (UniqueConstraint("user_id", "company_id", "event", name="uq_notification_pref"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    event: Mapped[str] = mapped_column(String(30))
    enabled: Mapped[bool] = mapped_column(default=True, server_default=sa_true())


class Notification(Base):
    """Powiadomienie firmy (kolejka do wyslania i historia). Wysyla je zadanie w tle (app/notify.py)."""

    __tablename__ = "notifications"
    __table_args__ = (Index("ix_notifications_unsent", "sent_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), index=True)
    event: Mapped[str] = mapped_column(String(30))
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(String(500), default="")
    url: Mapped[str] = mapped_column(String(300), default="/")
    # Chroni przed powtorzeniem tego samego powiadomienia (np. "po terminie" raz dziennie).
    dedupe_key: Mapped[str | None] = mapped_column(String(120), unique=True, nullable=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)  # tylko do tej osoby
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now())
    sent_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    delivered: Mapped[int] = mapped_column(Integer, default=0, server_default="0")


ONLINE_PAY_STATES = {"new": "rozpoczęta", "pending": "w trakcie", "paid": "zapłacona", "failed": "nieudana",
                     "cancelled": "anulowana"}


class PayLink(Base):
    """Publiczny link do zaplaty za dokument (/zaplac/<token>): faktura albo zamowienie. Jeden na dokument.
    Token jest losowy (nie da sie zgadnac numeru), strona pokazuje tylko sprzedawce, numer i kwote."""

    __tablename__ = "pay_links"

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), index=True)
    token: Mapped[str] = mapped_column(String(40), unique=True)
    invoice_id: Mapped[int | None] = mapped_column(ForeignKey("invoices.id", ondelete="CASCADE"), nullable=True, index=True)
    order_id: Mapped[int | None] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), nullable=True, index=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now())

    company: Mapped[Company] = relationship()
    invoice: Mapped[Invoice | None] = relationship()
    order: Mapped["Order | None"] = relationship()


class PayLinkVisit(Base):
    """Klient otworzyl strone platnosci (/zaplac/<token>). Zapisujemy tylko czas i rodzaj urzadzenia (bez IP).
    Wpis powstaje dopiero po sygnale od czlowieka na stronie (ruch myszy, dotyk, przewiniecie albo kilka sekund
    widocznej strony), bez zalogowanych uzytkownikow Sygnavo i bez znanych robotow (skanery linkow w poczcie)."""

    __tablename__ = "pay_link_visits"
    __table_args__ = (Index("ix_pay_visit_link_at", "link_id", "at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), index=True)
    link_id: Mapped[int] = mapped_column(ForeignKey("pay_links.id", ondelete="CASCADE"))
    at: Mapped[dt.datetime] = mapped_column(DateTime)  # czas polski bez strefy, jak daty maili
    device: Mapped[str] = mapped_column(String(10), default="")  # telefon / komputer


class OnlinePayment(Base):
    """Jedna proba zaplaty online u operatora (PayU). Po potwierdzeniu "paid" zapisujemy wplate na fakturze
    (InvoicePayment, metoda "online") albo oznaczamy zamowienie jako oplacone. `sandbox` = platnosc testowa."""

    __tablename__ = "online_payments"

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), index=True)
    link_id: Mapped[int] = mapped_column(ForeignKey("pay_links.id", ondelete="CASCADE"), index=True)
    integration_id: Mapped[int | None] = mapped_column(ForeignKey("integrations.id", ondelete="SET NULL"), nullable=True)
    provider: Mapped[str] = mapped_column(String(20), default="payu")
    ext_id: Mapped[str] = mapped_column(String(64), unique=True)  # nasz identyfikator u operatora (extOrderId)
    provider_order_id: Mapped[str] = mapped_column(String(64), default="", index=True)
    method: Mapped[str] = mapped_column(String(20), default="")  # blik / wszystkie
    amount: Mapped[Decimal] = mapped_column(Money)
    currency: Mapped[str] = mapped_column(String(3), default="PLN")
    state: Mapped[str] = mapped_column(String(10), default="new")  # ONLINE_PAY_STATES
    provider_status: Mapped[str] = mapped_column(String(30), default="")
    sandbox: Mapped[bool] = mapped_column(default=True)
    payment_id: Mapped[int | None] = mapped_column(ForeignKey("invoice_payments.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now())
    paid_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)

    link: Mapped[PayLink] = relationship()

    @property
    def state_label(self) -> str:
        return ONLINE_PAY_STATES.get(self.state, self.state)


# ---------------------------------------------------------------- Pracownicy (modul "pracownicy", app/pracownicy.py)


class Employee(Base):
    """Pracownik firmy (kartoteka). Konto do panelu pracownika (rola "pracownik") jest opcjonalne: user_id."""

    __tablename__ = "employees"

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", name="fk_employees_company"), index=True)
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL", name="fk_employees_user"), nullable=True, index=True)
    first_name: Mapped[str] = mapped_column(String(100), default="")
    last_name: Mapped[str] = mapped_column(String(100), default="")
    email: Mapped[str] = mapped_column(String(200), default="", server_default="")
    phone: Mapped[str] = mapped_column(String(40), default="", server_default="")
    address: Mapped[str] = mapped_column(Text, default="", server_default="")
    position: Mapped[str] = mapped_column(String(120), default="", server_default="")
    contract_kind: Mapped[str] = mapped_column(String(20), default="praca", server_default="praca")
    contract_from: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    contract_to: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    fte: Mapped[Decimal] = mapped_column(Numeric(4, 2), default=Decimal("1.00"), server_default="1.00")
    # Norma dobowa w minutach (pelny etat 480 = 8 h; przy niepelnym etacie np. 240).
    daily_minutes: Mapped[int] = mapped_column(Integer, default=480, server_default="480")
    # Wczesniejszy staz wliczany do urlopu (inni pracodawcy, szkola, okresy z zaswiadczenia ZUS), w miesiacach.
    prior_months: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # Art. 149 par. 2 KP (zadaniowy czas pracy, kadra zarzadzajaca, ryczalt): bez ewidencji godzin.
    no_hours: Mapped[bool] = mapped_column(default=False, server_default=sa_false())
    # System czasu pracy (KP art. 129, 135, 140, 140^1): podstawowy | rownowazny | ruchomy | zadaniowy.
    work_system: Mapped[str] = mapped_column(String(20), default="podstawowy", server_default="podstawowy")
    notes: Mapped[str] = mapped_column(Text, default="", server_default="")  # tylko dla szefa
    active: Mapped[bool] = mapped_column(default=True, server_default=sa_true())
    ended_on: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now())

    user: Mapped["User | None"] = relationship(foreign_keys=[user_id])

    @property
    def name(self) -> str:
        return f"{self.first_name} {self.last_name}".strip() or "Pracownik"


class LeaveYear(Base):
    """Wymiar urlopu wypoczynkowego pracownika w roku: dni nalezne w tym roku i zalegle z poprzedniego."""

    __tablename__ = "employee_leave_years"
    __table_args__ = (UniqueConstraint("employee_id", "year", name="uq_employee_leave_year"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", name="fk_leave_years_company"), index=True)
    employee_id: Mapped[int] = mapped_column(
        ForeignKey("employees.id", ondelete="CASCADE", name="fk_leave_years_employee"), index=True)
    year: Mapped[int] = mapped_column(Integer)
    days: Mapped[int] = mapped_column(Integer, default=0)
    carryover: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    auto: Mapped[bool] = mapped_column(default=True, server_default=sa_true())  # False = poprawione recznie


class Absence(Base):
    """Wniosek albo wpis nieobecnosci (urlop, L4, krwiodawstwo...). Status: pending/approved/rejected/cancelled."""

    __tablename__ = "absences"
    __table_args__ = (Index("ix_absences_company_from", "company_id", "date_from"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", name="fk_absences_company"), index=True)
    employee_id: Mapped[int] = mapped_column(
        ForeignKey("employees.id", ondelete="CASCADE", name="fk_absences_employee"), index=True)
    kind: Mapped[str] = mapped_column(String(20))
    date_from: Mapped[dt.date] = mapped_column(Date)
    date_to: Mapped[dt.date] = mapped_column(Date)
    hours: Mapped[int] = mapped_column(Integer, default=0, server_default="0")  # >0: czesc dnia (w godzinach)
    days: Mapped[int] = mapped_column(Integer, default=0, server_default="0")  # dni robocze w okresie
    status: Mapped[str] = mapped_column(String(10), default="pending")
    comment: Mapped[str] = mapped_column(Text, default="", server_default="")
    answer: Mapped[str] = mapped_column(Text, default="", server_default="")
    created_by: Mapped[str] = mapped_column(String(100), default="", server_default="")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now())
    decided_by: Mapped[str] = mapped_column(String(100), default="", server_default="")
    decided_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    # prosba pracownika o zmiane dat zaakceptowanej nieobecnosci (czeka na decyzje szefa)
    change_from: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    change_to: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    change_note: Mapped[str] = mapped_column(Text, default="", server_default="")

    employee: Mapped[Employee] = relationship()
    files: Mapped[list["AbsenceFile"]] = relationship(cascade="all, delete-orphan", order_by="AbsenceFile.id")
    changes: Mapped[list["AbsenceChange"]] = relationship(cascade="all, delete-orphan", order_by="AbsenceChange.id")


class AbsenceChange(Base):
    """Historia zmian dat nieobecnosci: kto, kiedy, stare i nowe daty. status: done (zmienione), rejected
    (szef nie zgodzil sie na prosbe pracownika), cancelled (pracownik wycofal prosbe)."""

    __tablename__ = "absence_changes"

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", name="fk_absence_changes_company"), index=True)
    absence_id: Mapped[int] = mapped_column(
        ForeignKey("absences.id", ondelete="CASCADE", name="fk_absence_changes_absence"), index=True)
    old_from: Mapped[dt.date] = mapped_column(Date)
    old_to: Mapped[dt.date] = mapped_column(Date)
    new_from: Mapped[dt.date] = mapped_column(Date)
    new_to: Mapped[dt.date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(10), default="done", server_default="done")
    note: Mapped[str] = mapped_column(Text, default="", server_default="")
    by: Mapped[str] = mapped_column(String(100), default="", server_default="")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now())


class AbsenceFile(StoredFile, Base):
    """Zalacznik wniosku (zaswiadczenie krwiodawcy, L4, skierowanie). Plik w bazie albo w magazynie plikow."""

    __tablename__ = "absence_files"
    STORAGE_KIND = "pracownicy"

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", name="fk_absence_files_company"), index=True)
    absence_id: Mapped[int] = mapped_column(
        ForeignKey("absences.id", ondelete="CASCADE", name="fk_absence_files_absence"), index=True)
    filename: Mapped[str] = mapped_column(String(200), default="")
    content_type: Mapped[str] = mapped_column(String(100), default="application/octet-stream")
    size: Mapped[int] = mapped_column(Integer, default=0)
    blob: Mapped[bytes | None] = mapped_column("data", LargeBinary, nullable=True)
    storage_key: Mapped[str] = mapped_column(String(120), default="", server_default="")
    added_by: Mapped[str] = mapped_column(String(100), default="")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now())


class TimeEntry(Base):
    """Wpis ewidencji czasu pracy: od-do w jednym dniu. Pracownik nie zmienia wpisu po zapisaniu;
    poprawia szef, a kazda zmiana trafia do TimeEntryChange. Usuniecie = deleted (wpis zostaje w historii)."""

    __tablename__ = "time_entries"
    __table_args__ = (Index("ix_time_entries_employee_day", "employee_id", "day"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", name="fk_time_entries_company"), index=True)
    employee_id: Mapped[int] = mapped_column(
        ForeignKey("employees.id", ondelete="CASCADE", name="fk_time_entries_employee"), index=True)
    day: Mapped[dt.date] = mapped_column(Date)
    start_at: Mapped[dt.datetime] = mapped_column(DateTime)
    end_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    break_minutes: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    note: Mapped[str] = mapped_column(String(300), default="", server_default="")
    source: Mapped[str] = mapped_column(String(10), default="pracownik")  # pracownik / szef
    created_by: Mapped[str] = mapped_column(String(100), default="", server_default="")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now())
    deleted: Mapped[bool] = mapped_column(default=False, server_default=sa_false())

    @property
    def minutes(self) -> int:
        if self.end_at is None:
            return 0
        return max(0, int((self.end_at - self.start_at).total_seconds() // 60) - (self.break_minutes or 0))


class TimeEntryChange(Base):
    """Historia poprawek ewidencji: kto, kiedy, dlaczego, co bylo, co jest (JSON)."""

    __tablename__ = "time_entry_changes"

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", name="fk_time_changes_company"), index=True)
    entry_id: Mapped[int] = mapped_column(
        ForeignKey("time_entries.id", ondelete="CASCADE", name="fk_time_changes_entry"), index=True)
    at: Mapped[dt.datetime] = mapped_column(DateTime)
    by: Mapped[str] = mapped_column(String(100), default="")
    reason: Mapped[str] = mapped_column(String(300), default="")
    before: Mapped[str] = mapped_column(Text, default="")
    after: Mapped[str] = mapped_column(Text, default="")


class TimeCorrection(Base):
    """Prosba pracownika o poprawke czasu pracy (sam nie moze zmienic wpisu). Status: open/done."""

    __tablename__ = "time_corrections"

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", name="fk_time_corrections_company"), index=True)
    employee_id: Mapped[int] = mapped_column(
        ForeignKey("employees.id", ondelete="CASCADE", name="fk_time_corrections_employee"), index=True)
    day: Mapped[dt.date] = mapped_column(Date)
    text: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(10), default="open")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now())
    done_by: Mapped[str] = mapped_column(String(100), default="", server_default="")
    done_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)

    employee: Mapped[Employee] = relationship()


class WorkMonth(Base):
    """Zamkniety miesiac ewidencji: po zamknieciu nikt nie zmienia czasu pracy ani nieobecnosci w tym miesiacu."""

    __tablename__ = "work_months"
    __table_args__ = (UniqueConstraint("company_id", "year", "month", name="uq_work_month"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", name="fk_work_months_company"), index=True)
    year: Mapped[int] = mapped_column(Integer)
    month: Mapped[int] = mapped_column(Integer)
    closed_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    closed_by: Mapped[str] = mapped_column(String(100), default="", server_default="")


class EmployeeDocument(StoredFile, Base):
    """Dokument z akt pracownika (CV, badania lekarskie, BHP, uprawnienia...) z data waznosci. Widzi szef i ksiegowosc;
    pracownik w Moim panelu widzi tylko rodzaj i date waznosci (wlasciciel 5.12.2026), bez pliku."""

    __tablename__ = "employee_documents"
    STORAGE_KIND = "pracownicy"

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", name="fk_employee_documents_company"),
                                            index=True)
    employee_id: Mapped[int] = mapped_column(
        ForeignKey("employees.id", ondelete="CASCADE", name="fk_employee_documents_employee"), index=True)
    kind: Mapped[str] = mapped_column(String(30), default="inny")
    title: Mapped[str] = mapped_column(String(200), default="", server_default="")
    issued_on: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    valid_until: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    note: Mapped[str] = mapped_column(Text, default="", server_default="")
    filename: Mapped[str] = mapped_column(String(200), default="", server_default="")
    content_type: Mapped[str] = mapped_column(String(100), default="application/octet-stream")
    size: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    blob: Mapped[bytes | None] = mapped_column("data", LargeBinary, nullable=True)
    storage_key: Mapped[str] = mapped_column(String(120), default="", server_default="")
    added_by: Mapped[str] = mapped_column(String(100), default="", server_default="")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now())

    employee: Mapped[Employee] = relationship()


class MonthConfirmation(Base):
    """Pracownik potwierdza godziny z zamknietego miesiaca w przegladarce (telefon): data, urzadzenie, podpis palcem.
    To potwierdzenie w programie, nie kwalifikowany podpis elektroniczny. Kolejne potwierdzenie = nowy wiersz."""

    __tablename__ = "month_confirmations"

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", name="fk_month_confirmations_company"),
                                            index=True)
    employee_id: Mapped[int] = mapped_column(
        ForeignKey("employees.id", ondelete="CASCADE", name="fk_month_confirmations_employee"), index=True)
    year: Mapped[int] = mapped_column(Integer)
    month: Mapped[int] = mapped_column(Integer)
    worked: Mapped[int] = mapped_column(Integer, default=0)  # minuty w chwili potwierdzenia
    norm: Mapped[int] = mapped_column(Integer, default=0)
    signature: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)  # PNG z podpisu palcem
    ip: Mapped[str] = mapped_column(String(64), default="", server_default="")
    device: Mapped[str] = mapped_column(String(300), default="", server_default="")
    by_login: Mapped[str] = mapped_column(String(200), default="", server_default="")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now())


class DocFolder(Base):
    """Folder w module Dokumenty (app/dokumenty.py). parent_id = None: folder glowny firmy."""

    __tablename__ = "doc_folders"

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", name="fk_doc_folders_company"), index=True)
    parent_id: Mapped[int | None] = mapped_column(
        ForeignKey("doc_folders.id", ondelete="CASCADE", name="fk_doc_folders_parent"), nullable=True, index=True)
    name: Mapped[str] = mapped_column(String(120), default="")
    created_by: Mapped[str] = mapped_column(String(100), default="")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now())


class Document(StoredFile, Base):
    """Plik w module Dokumenty: w folderze (albo glownym), opcjonalnie powiazany z kontrahentem i umowa.
    Usuniety trafia do kosza (deleted_at) i po 30 dniach jest kasowany na stale (app/dokumenty.py)."""

    __tablename__ = "documents"
    STORAGE_KIND = "dokumenty"

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", name="fk_documents_company"), index=True)
    folder_id: Mapped[int | None] = mapped_column(
        ForeignKey("doc_folders.id", ondelete="SET NULL", name="fk_documents_folder"), nullable=True, index=True)
    contractor_id: Mapped[int | None] = mapped_column(
        ForeignKey("contractors.id", ondelete="SET NULL", name="fk_documents_contractor"), nullable=True, index=True)
    recurring_id: Mapped[int | None] = mapped_column(
        ForeignKey("recurring_invoices.id", ondelete="SET NULL", name="fk_documents_recurring"), nullable=True,
        index=True)
    title: Mapped[str] = mapped_column(String(200), default="")
    filename: Mapped[str] = mapped_column(String(200), default="")
    content_type: Mapped[str] = mapped_column(String(100), default="application/octet-stream")
    size: Mapped[int] = mapped_column(Integer, default=0)
    note: Mapped[str] = mapped_column(Text, default="", server_default="")
    blob: Mapped[bytes | None] = mapped_column("data", LargeBinary, nullable=True)
    storage_key: Mapped[str] = mapped_column(String(120), default="", server_default="")
    added_by: Mapped[str] = mapped_column(String(100), default="")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    deleted_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True, index=True)
    deleted_by: Mapped[str] = mapped_column(String(100), default="", server_default="")

    folder: Mapped[DocFolder | None] = relationship()
    contractor: Mapped["Contractor | None"] = relationship()


# ---------------------------------------------------------------- modul Apartamenty (wlasciciel 5.12.2026)

class Apartment(Base):
    """Apartament (lokal na doby) firmy: dane dla goscia, ceny, domyslna osoba do sprzatania, lista kontrolna."""

    __tablename__ = "apartments"

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", name="fk_apartments_company"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    address: Mapped[str] = mapped_column(String(300), default="", server_default="")
    max_guests: Mapped[int] = mapped_column(Integer, default=2, server_default="2")
    beds: Mapped[str] = mapped_column(String(120), default="", server_default="")
    description: Mapped[str] = mapped_column(Text, default="", server_default="")
    color: Mapped[str] = mapped_column(String(9), default="#2563eb", server_default="#2563eb")
    # Numer z rejestru CWTON (ustawa o najmie krotkoterminowym); pusty = ostrzezenie przy apartamencie.
    cwton: Mapped[str] = mapped_column(String(40), default="", server_default="")
    checkin_time: Mapped[str] = mapped_column(String(5), default="15:00", server_default="15:00")
    checkout_time: Mapped[str] = mapped_column(String(5), default="11:00", server_default="11:00")
    # Instrukcja dla goscia: dojazd, kod do drzwi albo skrytki, wifi.
    access_info: Mapped[str] = mapped_column(Text, default="", server_default="")
    # Wlasciciel lokalu, gdy firma zarzadza cudzymi apartamentami (kontrahent).
    owner_contractor_id: Mapped[int | None] = mapped_column(
        ForeignKey("contractors.id", ondelete="SET NULL", name="fk_apartments_owner"), nullable=True, index=True)
    # Ceny brutto (za noc, sprzatanie, dodatkowa osoba za noc), VAT uslugi noclegowej domyslnie 8%.
    base_price: Mapped[Decimal | None] = mapped_column(Money, nullable=True)
    weekend_price: Mapped[Decimal | None] = mapped_column(Money, nullable=True)
    min_nights: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    cleaning_fee: Mapped[Decimal | None] = mapped_column(Money, nullable=True)
    included_guests: Mapped[int] = mapped_column(Integer, default=2, server_default="2")
    extra_guest_fee: Mapped[Decimal | None] = mapped_column(Money, nullable=True)
    long_stay_nights: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    long_stay_pct: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # Oplata miejscowa (gmina) za osobe i noc: pokazywana do pobrania, nie wchodzi do faktury.
    local_fee: Mapped[Decimal | None] = mapped_column(Money, nullable=True)
    vat_rate: Mapped[str] = mapped_column(String(5), default="8", server_default="8")
    cleaner_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL", name="fk_apartments_cleaner"), nullable=True, index=True)
    # Lista kontrolna sprzatania, jedna rzecz w linii.
    checklist: Mapped[str] = mapped_column(Text, default="", server_default="")
    active: Mapped[bool] = mapped_column(default=True, server_default=sa_true())
    position: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now())

    owner: Mapped["Contractor | None"] = relationship(foreign_keys=[owner_contractor_id])
    cleaner: Mapped["User | None"] = relationship(foreign_keys=[cleaner_user_id])

    @property
    def checklist_items(self) -> list[str]:
        return [ln.strip() for ln in (self.checklist or "").splitlines() if ln.strip()]


class ApartmentSeason(Base):
    """Sezon cenowy: w tych dniach (noce od-do wlacznie) cena za noc jest inna. Bez apartamentu = wszystkie."""

    __tablename__ = "apartment_seasons"

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", name="fk_apartment_seasons_company"), index=True)
    apartment_id: Mapped[int | None] = mapped_column(
        ForeignKey("apartments.id", ondelete="CASCADE", name="fk_apartment_seasons_apartment"), nullable=True, index=True)
    name: Mapped[str] = mapped_column(String(120), default="")
    date_from: Mapped[dt.date] = mapped_column(Date)
    date_to: Mapped[dt.date] = mapped_column(Date)
    price: Mapped[Decimal] = mapped_column(Money)
    min_nights: Mapped[int] = mapped_column(Integer, default=0, server_default="0")

    apartment: Mapped[Apartment | None] = relationship()


RESERVATION_STATUSES = {"tentative": "wstępna", "confirmed": "potwierdzona", "checked_in": "zameldowany",
                        "checked_out": "wymeldowany", "cancelled": "odwołana", "no_show": "nie przyjechał"}
RESERVATION_SOURCES = {"telefon": "telefon", "mail": "e-mail", "strona": "strona", "booking": "Booking.com",
                       "airbnb": "Airbnb", "inne": "inne"}


class Reservation(Base):
    """Rezerwacja apartamentu: gosc, przyjazd i wyjazd (noce = dni miedzy nimi), cena, zaliczka, faktura."""

    __tablename__ = "reservations"
    __table_args__ = (Index("ix_reservations_company_dates", "company_id", "date_from", "date_to"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", name="fk_reservations_company"), index=True)
    apartment_id: Mapped[int] = mapped_column(
        ForeignKey("apartments.id", ondelete="CASCADE", name="fk_reservations_apartment"), index=True)
    contractor_id: Mapped[int | None] = mapped_column(
        ForeignKey("contractors.id", ondelete="SET NULL", name="fk_reservations_contractor"), nullable=True, index=True)
    guests: Mapped[int] = mapped_column(Integer, default=2, server_default="2")
    date_from: Mapped[dt.date] = mapped_column(Date)
    date_to: Mapped[dt.date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(12), default="confirmed")
    source: Mapped[str] = mapped_column(String(12), default="telefon", server_default="telefon")
    price_total: Mapped[Decimal | None] = mapped_column(Money, nullable=True)
    deposit: Mapped[Decimal | None] = mapped_column(Money, nullable=True)
    paid: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"), server_default="0")
    security_deposit: Mapped[Decimal | None] = mapped_column(Money, nullable=True)
    notes: Mapped[str] = mapped_column(Text, default="", server_default="")
    proforma_id: Mapped[int | None] = mapped_column(
        ForeignKey("invoices.id", ondelete="SET NULL", name="fk_reservations_proforma"), nullable=True)
    invoice_id: Mapped[int | None] = mapped_column(
        ForeignKey("invoices.id", ondelete="SET NULL", name="fk_reservations_invoice"), nullable=True)
    created_by: Mapped[str] = mapped_column(String(100), default="")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now())

    apartment: Mapped[Apartment] = relationship()
    contractor: Mapped["Contractor | None"] = relationship()

    @property
    def nights(self) -> int:
        return max(0, (self.date_to - self.date_from).days)

    @property
    def status_label(self) -> str:
        return RESERVATION_STATUSES.get(self.status, self.status)

    @property
    def source_label(self) -> str:
        return RESERVATION_SOURCES.get(self.source, self.source)

    @property
    def guest_label(self) -> str:
        c = self.contractor
        return (c.short_name or c.name) if c is not None else "bez gościa"

    @property
    def to_pay(self) -> Decimal:
        return max(Decimal("0"), (self.price_total or Decimal("0")) - (self.paid or Decimal("0")))


CLEANING_STATUSES = {"todo": "do sprzątania", "in_progress": "w trakcie", "done": "gotowe", "checked": "sprawdzone"}


class CleaningTask(Base):
    """Sprzatanie apartamentu po wyjezdzie goscia (jedno na rezerwacje) albo dodane recznie."""

    __tablename__ = "cleaning_tasks"
    __table_args__ = (Index("ix_cleaning_tasks_company_day", "company_id", "day"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", name="fk_cleaning_tasks_company"), index=True)
    apartment_id: Mapped[int] = mapped_column(
        ForeignKey("apartments.id", ondelete="CASCADE", name="fk_cleaning_tasks_apartment"), index=True)
    reservation_id: Mapped[int | None] = mapped_column(
        ForeignKey("reservations.id", ondelete="SET NULL", name="fk_cleaning_tasks_reservation"), nullable=True,
        unique=True)
    day: Mapped[dt.date] = mapped_column(Date)
    assignee_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL", name="fk_cleaning_tasks_assignee"), nullable=True, index=True)
    status: Mapped[str] = mapped_column(String(12), default="todo", server_default="todo")
    # Odhaczone punkty listy kontrolnej (JSON lista tekstow).
    checked_json: Mapped[str] = mapped_column(Text, default="[]", server_default="[]")
    problem: Mapped[str] = mapped_column(Text, default="", server_default="")
    note: Mapped[str] = mapped_column(Text, default="", server_default="")
    started_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    done_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    done_by: Mapped[str] = mapped_column(String(100), default="", server_default="")
    checked_by: Mapped[str] = mapped_column(String(100), default="", server_default="")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now())

    apartment: Mapped[Apartment] = relationship()
    assignee: Mapped["User | None"] = relationship(foreign_keys=[assignee_user_id])
    photos: Mapped[list["CleaningPhoto"]] = relationship(cascade="all, delete-orphan", order_by="CleaningPhoto.id")

    @property
    def status_label(self) -> str:
        return CLEANING_STATUSES.get(self.status, self.status)

    @property
    def is_ready(self) -> bool:
        return self.status in ("done", "checked")


class CleaningPhoto(StoredFile, Base):
    """Zdjecie ze sprzatania (usterka, brak, zniszczenie). Plik w bazie albo w magazynie plikow."""

    __tablename__ = "cleaning_photos"
    STORAGE_KIND = "sprzatanie"

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", name="fk_cleaning_photos_company"), index=True)
    task_id: Mapped[int] = mapped_column(
        ForeignKey("cleaning_tasks.id", ondelete="CASCADE", name="fk_cleaning_photos_task"), index=True)
    filename: Mapped[str] = mapped_column(String(200), default="")
    content_type: Mapped[str] = mapped_column(String(100), default="application/octet-stream")
    size: Mapped[int] = mapped_column(Integer, default=0)
    blob: Mapped[bytes | None] = mapped_column("data", LargeBinary, nullable=True)
    storage_key: Mapped[str] = mapped_column(String(120), default="", server_default="")
    added_by: Mapped[str] = mapped_column(String(100), default="")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now())


class DataMigration(Base):
    """Przeniesienie danych z innego programu (Ustawienia -> Przeniesienie danych), np. z iFirma.
    Tylko w jedna strone: Sygnavo czyta dane starego programu, niczego w nim nie zmienia. Prace robi zadanie
    w tle "data-migrations" (app/migracje.py). Klucz dostepu jest zaszyfrowany i kasowany po zakonczeniu."""

    __tablename__ = "data_migrations"

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", name="fk_data_migrations_company"), index=True)
    source: Mapped[str] = mapped_column(String(20))  # "ifirma"
    login: Mapped[str] = mapped_column(String(200), default="")
    secret: Mapped[str] = mapped_column(Text, default="")  # app/secretbox.seal; "" po zakonczeniu
    date_from: Mapped[dt.date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(10), default="queued")  # queued / running / done / error
    progress: Mapped[str] = mapped_column(String(300), default="")
    result: Mapped[str] = mapped_column(Text, default="")  # JSON z licznikami
    error: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[str] = mapped_column(String(100), default="")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now())
    started_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    finished_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
