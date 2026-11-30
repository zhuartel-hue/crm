"""Licznik nieprzeczytanych maili przy nazwie firmy (gora menu): liczy jak Poczta, osobno dla kazdej firmy,
bez cudzych organizacji, odswiezany bez przeladowania (GET /poczta/nieprzeczytane)."""
import datetime as dt
import re

import sqlalchemy as sa


def _box(db, company_id, email):
    from app import secretbox
    from app.models import MailAccount

    acc = MailAccount(company_id=company_id, email=email, imap_host="imap.x", smtp_host="smtp.x", username=email,
                      password_enc=secretbox.seal("h"), sync_state="{}", last_error="")
    db.add(acc)
    db.flush()
    return acc


def _mail(db, acc, **kw):
    from app.models import MailMessage

    m = MailMessage(account_id=acc.id, direction=kw.pop("direction", "in"), subject=kw.pop("subject", "Temat"),
                    from_addr="k@x.pl", to_addrs=acc.email, date=dt.datetime(2026, 11, 30, 9, 0), **kw)
    db.add(m)
    db.flush()
    return m


def _setup(db):
    from tests.test_users import _second_org
    from app.models import Company

    a, b = db.scalars(sa.select(Company).order_by(Company.id)).all()[:2]
    acc_a, acc_a2, acc_b = _box(db, a.id, "a@x.pl"), _box(db, a.id, "a2@x.pl"), _box(db, b.id, "b@x.pl")
    for _ in range(3):
        _mail(db, acc_a)
    _mail(db, acc_a2)                                  # druga skrzynka tej samej firmy tez sie liczy
    _mail(db, acc_a, seen=True)                        # przeczytany
    _mail(db, acc_a, box="archiwum")                   # archiwum
    _mail(db, acc_a, box="spam")                       # spam
    _mail(db, acc_a, direction="out")                  # wyslany
    _mail(db, acc_a, direction="drf")                  # roboczy
    archiwum = _box(db, a.id, "archiwum-firmao@x.pl")  # nieaktywna skrzynka z importu (np. Firmao) nie liczy sie
    archiwum.active = False
    for _ in range(5):
        _mail(db, archiwum)
    first_b = _mail(db, acc_b)
    _mail(db, acc_b)
    db.commit()
    obca_id, _ = _second_org(db)
    acc_o = _box(db, obca_id, "o@x.pl")
    for _ in range(7):
        _mail(db, acc_o)
    db.commit()
    return a.id, b.id, obca_id, first_b.id


def test_badge_counts_per_company_like_mailbox(client):
    from app.db import SessionLocal

    with SessionLocal() as db:
        a, b, obca, first_b = _setup(db)
    d = client.get("/poczta/nieprzeczytane").json()["firmy"]
    assert d == {str(a): 4, str(b): 2}                 # obca organizacja nie wystepuje wcale
    assert client.get("/poczta/nieprzeczytane").headers["cache-control"] == "no-store"

    page = client.get("/faktury").text
    badges = dict(re.findall(r'data-mnew-co="(\d+)"[^>]*>(\d+)<', page))
    assert badges[str(a)] == "4" and badges[str(b)] == "2" and str(obca) not in badges
    # ten sam licznik co w Poczcie (Odebrane)
    assert re.search(r"Odebrane.{0,200}?\b4\b", client.get("/poczta").text, re.S)
    # kropka na menu (telefon): inna firma ma nowe maile
    assert re.search(r'id="mdot"(?![^>]*hidden)', page)

    # przeczytanie maila w drugiej firmie zmniejsza jej licznik
    client.post(f"/firma/{b}")
    assert client.get(f"/poczta/{first_b}").status_code == 200
    assert client.get("/poczta/nieprzeczytane").json()["firmy"] == {str(a): 4, str(b): 1}


def test_badge_hidden_when_zero_and_for_role_without_mail(client):
    from app import password as pw
    from app.db import SessionLocal
    from app.models import Company, User

    with SessionLocal() as db:
        a = db.scalars(sa.select(Company).order_by(Company.id)).first()
        _box(db, a.id, "a@x.pl")
        admin = db.scalar(sa.select(User).where(User.login == "admin"))
        db.add(User(organisation_id=admin.organisation_id, login="mag@x.pl", role="magazyn",
                    password_hash=pw.hash_password("haslo-magazynu-1")))
        db.commit()
    page = client.get("/").text
    assert re.search(rf'data-mnew-co="{a.id}" hidden', page)
    assert 'id="mdot" title="Nowe maile w innej firmie" hidden' in page

    client.get("/logout")
    client.post("/login", data={"login": "mag@x.pl", "password": "haslo-magazynu-1"})
    assert "data-mnew-co" not in client.get("/wz").text
    assert client.get("/poczta/nieprzeczytane").status_code == 403
