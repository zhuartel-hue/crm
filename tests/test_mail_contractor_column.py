"""Poczta: kolumna Kontrahent na liscie Odebrane i Wyslane (wlasciciel 3.12.2026: "kolumna, ktora bedzie wskazywala
kontrahenta od razu, jesli mozna po mailu przypisac").

Odebrany: po adresie nadawcy, wyslany: po odbiorcach (Do, potem DW). Adres kontrahenta lub jego faktur, potem adres
osoby kontaktowej. Mail juz przypisany pokazuje swojego kontrahenta. Nic nie pasuje: komorka pusta. Kontrahent innej
firmy nigdy (marki osobno)."""
import datetime as dt
import re

from sqlalchemy import select

NOW = dt.datetime(2027, 1, 18, 10, 0)


def _seed():
    from app.db import SessionLocal
    from app.models import Company, Contact, Contractor, MailAccount, MailMessage

    with SessionLocal() as db:
        co = db.scalar(select(Company).order_by(Company.id))
        other = Company(name="Obca firma", short_name="Obca", nip="1111111111")
        db.add(other)
        db.flush()
        zremb = Contractor(company_id=co.id, name="ZREMB CHOJNICE SPÓŁKA AKCYJNA Z BARDZO DŁUGĄ NAZWĄ", short_name="Zremb",
                           email="biuro@zremb.pl; handel@zremb.pl", invoice_email="faktury@zremb.pl")
        kowal = Contractor(company_id=co.id, name="Kowalski Usługi", email="")
        obcy = Contractor(company_id=other.id, name="OBCY KONTRAHENT", email="obcy@obcy.pl")
        db.add_all([zremb, kowal, obcy])
        db.flush()
        db.add(Contact(company_id=co.id, contractor_id=kowal.id, first_name="Jan", last_name="Kowalski",
                       email="Jan.Kowalski@gmail.com"))
        acc = MailAccount(company_id=co.id, email="info@firma.pl", display_name="Firma", imap_host="i", smtp_host="s")
        db.add(acc)
        db.flush()

        def mail(i, **kw):
            m = MailMessage(account_id=acc.id, subject=f"Mail {i}", date=NOW - dt.timedelta(minutes=i), seen=True, **kw)
            db.add(m)
            return m

        mail(1, direction="in", from_addr="handel@zremb.pl", from_name="Anna z Zremb")       # adres kontrahenta
        mail(2, direction="in", from_addr="jan.kowalski@gmail.com")                         # osoba kontaktowa
        mail(3, direction="in", from_addr="nieznany@example.com")                           # nic
        mail(4, direction="in", from_addr="obcy@obcy.pl")                                   # inna firma: nic
        mail(5, direction="out", from_addr="info@firma.pl", to_addrs="Ktos <ktos@example.com>",
             cc_addrs="faktury@zremb.pl")                                                   # odbiorca w DW
        mail(6, direction="out", from_addr="info@firma.pl", to_addrs="nieznany@example.com")
        mail(7, direction="in", from_addr="nieznany2@example.com", contractor_id=kowal.id)  # juz przypisany
        db.commit()
        return dict(zremb=zremb.id, kowal=kowal.id, obcy=obcy.id)


def _cells(html):
    """{temat: (id kontrahenta albo None, tekst komorki, title)} z kolumny Kontrahent."""
    out = {}
    for row in re.findall(r'<a class="mrow.*?</a>', html, re.S):
        subj = re.search(r'<span class="mt">([^<]*)</span>', row).group(1)
        cell = re.search(r'<span class="mkt"(?: title="([^"]*)")?>(.*?)</span>\s*<span class="msub">', row, re.S)
        assert cell, row
        cid = re.search(r'data-href="/kontrahenci/(\d+)"', cell.group(2))
        out[subj] = (int(cid.group(1)) if cid else None, re.sub(r"<[^>]+>", "", cell.group(2)), cell.group(1))
    return out


def test_contractor_column_received_and_sent(client):
    ids = _seed()
    got = _cells(client.get("/poczta?f=odebrane").text)
    assert got["Mail 1"][0] == ids["zremb"]
    assert got["Mail 1"][1] == "Zremb"                                   # nazwa skrocona, jak na listach
    assert got["Mail 1"][2].startswith("ZREMB CHOJNICE")                 # pelna nazwa po najechaniu
    assert got["Mail 2"][0] == ids["kowal"]                              # adres osoby kontaktowej (inna wielkosc liter)
    assert got["Mail 3"] == (None, "", None)                             # brak dopasowania: pusto
    assert got["Mail 4"] == (None, "", None)                             # kontrahent innej firmy: nigdy
    assert got["Mail 7"][0] == ids["kowal"]                              # przypisany wczesniej
    sent = _cells(client.get("/poczta?f=wyslane").text)
    assert sent["Mail 5"][0] == ids["zremb"]                             # odbiorca w DW
    assert sent["Mail 6"] == (None, "", None)
    html = client.get("/poczta?f=odebrane").text
    assert "badge mk" not in html                                        # kontrahent nie jest juz powtarzany w znacznikach


def test_contractor_column_reads_nothing_back(client):
    """Kolumna tylko pokazuje: nie zapisuje kontrahenta w mailu (karta kontrahenta i tak szuka po adresach)."""
    from app.db import SessionLocal
    from app.models import MailMessage

    _seed()
    client.get("/poczta?f=odebrane")
    with SessionLocal() as db:
        m = db.scalar(select(MailMessage).where(MailMessage.subject == "Mail 1"))
        assert m.contractor_id is None


def test_list_contractors_query_count(client):
    """200 maili bez kontrahenta: stala liczba zapytan (bez zapytania na kazdy mail)."""
    from sqlalchemy import event

    from app.db import SessionLocal, engine
    from app.mail.service import list_contractors
    from app.models import MailMessage

    _seed()
    with SessionLocal() as db:
        acc_id = db.scalar(select(MailMessage.account_id))
        for i in range(200):
            db.add(MailMessage(account_id=acc_id, direction="in", subject=f"x{i}", from_addr="jan.kowalski@gmail.com",
                               date=NOW))
        db.commit()
        rows = db.scalars(select(MailMessage)).all()
        company_id = rows[0].account.company_id
        n = []
        listener = lambda *a: n.append(1)  # noqa: E731
        event.listen(engine, "before_cursor_execute", listener)
        try:
            found = list_contractors(db, company_id, rows)
        finally:
            event.remove(engine, "before_cursor_execute", listener)
        assert len(found) >= 200
        assert len(n) <= 30, len(n)


def test_row_without_contractor_marked(client):
    """Wiersz bez kontrahenta ma klase nk: na komputerze nadawca/odbiorca zajmuje miejsce pustej kolumny."""
    _seed()
    html = client.get("/poczta?f=odebrane").text
    rows = {re.search(r'<span class="mt">([^<]*)</span>', r).group(1): r.split(">", 1)[0]
            for r in re.findall(r'<a class="mrow.*?</a>', html, re.S)}
    assert " nk" in rows["Mail 3"] and " nk" not in rows["Mail 1"]
