"""Cala rozmowa przy otwartym mailu (wlasciciel 5.12.2026: "jak wejde w skrzynke odbiorcza powinienem widziec tez
historie mailowa tego watku, poniewaz musze sie przelaczac specjalnie do wyslane").

- odpowiedz z naglowkiem In-Reply-To laczy sie z oryginalem (tez po zmianie tematu, tez z Archiwum);
- odpowiedz bez naglowka ("Re:") dolacza do najblizszego wczesniejszego maila z tym tematem i ta sama osoba;
- dwa osobne "Zapytanie" od tej samej osoby to DWIE rozmowy (przypadek z 3.12 i 5.12.2026);
- spam, kosz, robocze nie wchodza do rozmowy;
- maile innej firmy i innej organizacji nigdy (nawet z tym samym Message-ID i tematem);
- pojedynczy mail wyglada jak dotad (bez sekcji rozmowy).
"""
import datetime as dt

from sqlalchemy import select

D = dt.datetime


def _seed():
    from app.db import SessionLocal
    from app.models import Company, MailAccount, MailMessage, Organisation

    with SessionLocal() as db:
        co = db.scalar(select(Company).order_by(Company.id))
        sister = Company(organisation_id=co.organisation_id, name="Siostrzana firma", short_name="Siostra", nip="2222222222")
        db.add(Organisation(id=777001, name="Obca org"))
        db.flush()
        alien = Company(id=777001, organisation_id=777001, name="OBCA TAJNE", short_name="Obca", nip="1111111111")
        db.add_all([sister, alien])
        db.flush()
        acc = MailAccount(company_id=co.id, email="info@sygnavo.test", display_name="Sygnavo", imap_host="i", smtp_host="s",
                          username="info@main.test")
        acc2 = MailAccount(company_id=co.id, email="biuro@sygnavo.test", imap_host="i", smtp_host="s")
        sacc = MailAccount(company_id=sister.id, email="info@siostra.test", imap_host="i", smtp_host="s")
        aacc = MailAccount(company_id=alien.id, email="info@obca.test", imap_host="i", smtp_host="s")
        db.add_all([acc, acc2, sacc, aacc])
        db.flush()
        ids = {}

        def mail(key, account, **kw):
            m = MailMessage(account_id=account.id, seen=True, **kw)
            db.add(m)
            db.flush()
            ids[key] = m.id

        klient = "arkadiusz@klient.test"
        # rozmowa 1 (3.12): pytanie + odpowiedz wyslana z Gmaila bez In-Reply-To
        mail("q1", acc, direction="in", subject="Zapytanie", from_addr=klient, from_name="Klient", to_addrs="info@sygnavo.test",
             date=D(2026, 12, 3, 15, 35), message_id="<q1@icloud>", body_text="Prosze o CENNIK-PYTANIE")
        mail("a1", acc, direction="out", subject="Re: Zapytanie", from_addr="info@sygnavo.test", to_addrs=klient,
             date=D(2026, 12, 3, 15, 42), message_id="<a1@gmail>", body_text="Oto CENNIK-ODPOWIEDZ")
        # rozmowa 2 (5.12): to samo "Zapytanie" od tej samej osoby = nowa rozmowa
        mail("q2", acc, direction="in", subject="Zapytanie", from_addr=klient, from_name="Klient", to_addrs="info@sygnavo.test",
             date=D(2026, 12, 5, 13, 33), message_id="<q2@icloud>", body_text="Jak podlaczyc GMAIL-PYTANIE")
        mail("a2", acc, direction="out", subject="Re: Zapytanie", from_addr="info@sygnavo.test", to_addrs=klient,
             date=D(2026, 12, 5, 14, 25), message_id="<a2@gmail>",
             body_text="Tak podlaczysz GMAIL-ODPOWIEDZ\r\n\r\nOn Sat, Dec 05, 2026 01:33 PM, Klient <\r\n"
                       "arkadiusz@klient.test> wrote:\r\n\r\n> Jak podlaczyc GMAIL-PYTANIE\r\n")
        mail("q3", acc, direction="in", subject="RE: Zapytanie", from_addr=klient, to_addrs="info@sygnavo.test",
             date=D(2026, 12, 5, 15, 0), message_id="<q3@icloud>", in_reply_to="<a2@gmail>", box="archiwum",
             body_text="Dziekuje DZIEKUJE-W-ARCHIWUM")
        # nie do rozmowy: spam, kosz, robocza
        mail("spam", acc, direction="in", subject="Re: Zapytanie", from_addr=klient, date=D(2026, 12, 5, 15, 5),
             in_reply_to="<a2@gmail>", box="spam", body_text="SPAM-NIE-POKAZUJ")
        mail("kosz", acc, direction="in", subject="Re: Zapytanie", from_addr=klient, date=D(2026, 12, 5, 15, 6),
             in_reply_to="<a2@gmail>", box="kosz", body_text="KOSZ-NIE-POKAZUJ")
        mail("drf", acc, direction="drf", subject="Re: Zapytanie", to_addrs=klient, date=D(2026, 12, 5, 15, 7),
             in_reply_to="<q3@icloud>", body_text="ROBOCZA-NIE-POKAZUJ")
        # inna firma tej samej organizacji i obca organizacja: ten sam Message-ID odpowiedzi i temat
        mail("sis", sacc, direction="in", subject="Re: Zapytanie", from_addr=klient, to_addrs="info@siostra.test",
             date=D(2026, 12, 5, 15, 10), in_reply_to="<a2@gmail>", body_text="SIOSTRA-TAJNE")
        mail("obca", aacc, direction="in", subject="Re: Zapytanie", from_addr=klient, to_addrs="info@obca.test",
             date=D(2026, 12, 5, 15, 11), in_reply_to="<a2@gmail>", message_id="<a2@gmail>", body_text="OBCA-TAJNE")
        # zmiana tematu w odpowiedzi + druga skrzynka tej samej firmy
        mail("t1", acc, direction="in", subject="Oferta lamp", from_addr="jan@hurt.test", to_addrs="info@sygnavo.test",
             date=D(2026, 11, 20, 9, 0), message_id="<t1@hurt>", body_text="LAMPY-1")
        mail("t2", acc2, direction="out", subject="Inny temat calkiem", from_addr="biuro@sygnavo.test", to_addrs="jan@hurt.test",
             date=D(2026, 11, 20, 10, 0), message_id="<t2@nasz>", in_reply_to="<t1@hurt>", body_text="LAMPY-2")
        mail("solo", acc, direction="in", subject="Samotny mail", from_addr="x@y.test", to_addrs="info@sygnavo.test",
             date=D(2026, 11, 1, 9, 0), message_id="<solo@y>", body_text="SAMOTNY")
        db.commit()
        return ids


def test_owner_case_two_separate_questions(client):
    ids = _seed()
    page = client.get(f"/poczta/{ids['q2']}").text
    assert 'id="rozmowa"' in page and "Cała rozmowa" in page
    assert "GMAIL-ODPOWIEDZ" in page and "DZIEKUJE-W-ARCHIWUM" in page and "w Archiwum" in page
    assert "CENNIK-PYTANIE" not in page and "CENNIK-ODPOWIEDZ" not in page  # osobna rozmowa z 3.12
    for secret in ("SPAM-NIE-POKAZUJ", "KOSZ-NIE-POKAZUJ", "ROBOCZA-NIE-POKAZUJ", "SIOSTRA-TAJNE", "OBCA-TAJNE"):
        assert secret not in page, secret
    # kolejnosc od najstarszej, zaznaczony otwarty mail, cytat schowany
    assert page.index("Jak podlaczyc GMAIL-PYTANIE") < page.index("Tak podlaczysz GMAIL-ODPOWIEDZ") < page.index("DZIEKUJE-W-ARCHIWUM")
    assert "ten mail" in page and "Pokaż cytowany tekst" in page
    assert "Cała rozmowa: 3 wiadomości" in page and "odebrane: 2, wysłane: 1" in page
    # rozmowa z 3.12 osobno, otwarta z Wyslanych
    old = client.get(f"/poczta/{ids['a1']}").text
    assert "CENNIK-PYTANIE" in old and "GMAIL-PYTANIE" not in old


def test_header_link_across_subject_and_mailboxes(client):
    ids = _seed()
    page = client.get(f"/poczta/{ids['t1']}").text
    assert "LAMPY-2" in page and "skrzynka biuro@sygnavo.test" in page
    page2 = client.get(f"/poczta/{ids['t2']}").text
    assert "LAMPY-1" in page2


def test_single_mail_unchanged(client):
    ids = _seed()
    page = client.get(f"/poczta/{ids['solo']}").text
    assert "SAMOTNY" in page and 'id="rozmowa"' not in page and "Cała rozmowa" not in page
    # przyciski maila bez zmian
    for b in ("← Wróć do listy", "Odpowiedz", "Archiwizuj", "Usuń"):
        assert b in page


def test_other_organisation_mail_never_opens_or_shows(client):
    ids = _seed()
    assert client.get(f"/poczta/{ids['obca']}").status_code == 404
    from app.db import SessionLocal
    from app.mail.thread import conversation
    from app.models import MailMessage

    with SessionLocal() as db:
        m = db.get(MailMessage, ids["q2"])
        got = {r.id for r in conversation(db, m)}
        assert got == {ids["q2"], ids["a2"], ids["q3"]}
        # z perspektywy obcej firmy jej mail nie dociaga naszych
        o = db.get(MailMessage, ids["obca"])
        assert {r.id for r in conversation(db, o)} == {ids["obca"]}
        s = db.get(MailMessage, ids["sis"])
        assert {r.id for r in conversation(db, s)} == {ids["sis"]}


def test_split_quote_and_subject_key():
    from app.mail.thread import is_reply, split_quote, subject_key

    assert subject_key("Re: Odp: FW: Zapytanie ") == "zapytanie" == subject_key("RE:  zapytanie")
    assert is_reply("Odp: x") and is_reply("RE[2]: x") and not is_reply("Zapytanie") and not is_reply("Fwd: x")
    main, q = split_quote("Dzien dobry\n\nW dniu 5.12.2026 o 13:33 Jan <j@x.pl> napisał(a):\n> stare")
    assert main == "Dzien dobry" and q.startswith("W dniu")
    main, q = split_quote("Ok\r\n\r\nOn Sat, Dec 05, 2026 01:33 PM, Jan <\r\nj@x.pl> wrote:\r\n\r\n> a")
    assert main == "Ok" and "wrote:" in q
    assert split_quote("Bez cytatu") == ("Bez cytatu", "")
