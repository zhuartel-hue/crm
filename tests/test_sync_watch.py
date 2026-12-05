"""Straznik pobierania (2.12.2026): zrodlo, ktore nie pobiera danych dluzej niz prog, daje powiadomienie
firmie i mail wlascicielowi Sygnavo; raz na dobe; po naprawie stan sie czysci."""
import datetime as dt


def test_stalled_ksef_and_bank_are_reported_once_a_day(client):
    from sqlalchemy import select

    from app import secretbox, sync_watch
    from app.db import SessionLocal
    from app.models import BankConnection, Company, MailAccount, Notification, SygnavoNotice

    now = dt.datetime(2026, 12, 2, 9, 0)
    with SessionLocal() as db:
        c = db.get(Company, 1)
        c.ksef_env, c.ksef_auth, c.ksef_token_enc = "test", "token", secretbox.seal("tok")
        c.ksef_purchase_synced_at = None
        c.ksef_purchase_error = "KSeF HTTP 429: Too Many Requests"
        db.add(BankConnection(company_id=1, aspsp_name="PKO BP", state="active", last_error="",
                              last_sync=now - dt.timedelta(hours=30)))
        db.add(BankConnection(company_id=1, aspsp_name="mBank", state="active", last_error="",
                              last_sync=now - dt.timedelta(hours=2)))  # dziala
        acc = MailAccount(company_id=1, email="info@test.pl", imap_host="imap.test.pl", last_error="login failed")
        db.add(acc)
        db.commit()
        probs = sync_watch.scan(db, now)
        assert sorted(p.source for p in probs) == ["bank", "ksef"]   # poczta: blad dopiero od teraz, bez alarmu
        notes = db.scalars(select(Notification).where(Notification.event == "blad_pobierania")).all()
        assert len(notes) == 2 and any("KSeF" in n.body or "429" in n.body for n in notes)
        owner = db.scalars(select(SygnavoNotice).where(SygnavoNotice.kind == "awaria")).all()
        assert len(owner) == 1 and "429" in owner[0].body and "PKO BP" in owner[0].body
        # godzine pozniej: bez nowych powiadomien (raz na dobe)
        sync_watch.scan(db, now + dt.timedelta(hours=1))
        assert db.query(Notification).filter(Notification.event == "blad_pobierania").count() == 2
        assert db.query(SygnavoNotice).filter(SygnavoNotice.kind == "awaria").count() == 1
        # poczta po 3 godzinach bledu jest zglaszana
        probs = sync_watch.scan(db, now + dt.timedelta(hours=3))
        assert "poczta" in {p.source for p in probs}
        # naprawione: KSeF pobral, stan czysci sie
        c = db.get(Company, 1)
        c.ksef_purchase_error = ""
        c.ksef_purchase_synced_at = dt.datetime(2026, 12, 2, 13, 0)  # czas warszawski
        db.get(MailAccount, acc.id).last_error = ""
        for b in db.scalars(select(BankConnection)):
            b.last_sync = now + dt.timedelta(hours=3)
        db.commit()
        assert sync_watch.scan(db, now + dt.timedelta(hours=4)) == []
        assert sync_watch._load(db) == {}


def test_retry_rules():
    import httpx

    from app import net

    seq = [503, 429, 200]
    slept = []
    r = net.send("GET", lambda: httpx.Response(seq.pop(0), headers={"Retry-After": "1"}), sleep=slept.append)
    assert r.status_code == 200 and slept == [1.0, 1.0]
    # POST po 503 nie jest ponawiany (moglby wykonac sie dwa razy), po 429 tak
    seq = [503, 200]
    assert net.send("POST", lambda: httpx.Response(seq.pop(0)), sleep=slept.append).status_code == 503
    seq = [429, 201]
    assert net.send("POST", lambda: httpx.Response(seq.pop(0)), sleep=lambda s: None).status_code == 201


def test_start_shows_stalled_ksef(client):
    from app import secretbox
    from app.db import SessionLocal
    from app.models import Company

    with SessionLocal() as db:
        c = db.get(Company, 1)
        c.ksef_env, c.ksef_auth, c.ksef_token_enc = "test", "token", secretbox.seal("tok")
        c.ksef_purchase_error = "KSeF HTTP 429: Too Many Requests"
        db.commit()
    page = client.get("/").text
    assert "Pobieranie kosztów z KSeF nie działa" in page and 'href="/koszty"' in page
