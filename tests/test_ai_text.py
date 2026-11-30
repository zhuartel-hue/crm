"""Poprawianie tekstu maila przez AI: ochrona linkow/obrazkow/znacznikow, limit miesieczny, modul per firma,
brak zapisu tresci maila, nic sie samo nie wysyla."""
from types import SimpleNamespace

import pytest
import sqlalchemy as sa


def _fake(calls, text=None, stop="end_turn"):
    def call(cfg, sent):
        calls.append({"cfg": cfg, "text": sent})
        out = text(sent) if callable(text) else (text if text is not None else sent)
        return SimpleNamespace(stop_reason=stop, model=cfg["model"],
                               content=[SimpleNamespace(type="text", text=out)],
                               usage=SimpleNamespace(input_tokens=900, output_tokens=450))
    return call


@pytest.fixture()
def key(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    monkeypatch.delenv("AI_TEXT_LIMIT", raising=False)


def _account(client):
    from app.db import SessionLocal
    from app.models import Company, MailAccount

    with SessionLocal() as db:
        c = db.scalars(sa.select(Company)).first()
        db.add(MailAccount(company_id=c.id, email="biuro@test.pl", display_name="Biuro", username="biuro@test.pl",
                           password_enc="", imap_host="imap.test", imap_port=993, smtp_host="smtp.test",
                           smtp_port=465, smtp_security="ssl", active=True))
        db.commit()


def test_protect_and_restore_roundtrip():
    from app import ai_text

    h = ('<div>dzien dobry,</div><div>faktura {numer} <a href="https://x.pl/p?a=1">zaplac</a></div>'
         '<span style="color:red">pilne</span><img src="https://a/b.png"> [logo firmy]'
         '<table style="x"><tr><td>stopka</td></tr></table>')
    text, keep = ai_text.protect(h)
    assert "https://" not in text and "{numer}" not in text and "[logo firmy]" not in text and "style=" not in text
    assert text.startswith("<p>dzien dobry,</p>")
    back = ai_text.restore(text, keep)
    assert '<a href="https://x.pl/p?a=1">zaplac</a>' in back and "{numer}" in back and "[logo firmy]" in back
    assert '<span style="color:red">pilne</span>' in back and '<table style="x"><tr><td>stopka</td></tr></table>' in back
    # zgubiony, zdublowany albo przestawiony znacznik = odrzucamy odpowiedz
    assert ai_text.restore(text.replace("⟦1⟧", "", 1), keep) is None
    assert ai_text.restore(text + "⟦1⟧", keep) is None
    assert ai_text.restore(text.replace("⟦2⟧zaplac⟦/2⟧", "⟦/2⟧zaplac⟦2⟧"), keep) is None
    # AI nie moze dopisac wlasnego HTML (np. linku czy obrazka)
    assert ai_text.restore(text + '<a href="https://zly.pl">x</a>', keep) is None
    assert ai_text.restore(text + "<b>ok</b><ul><li>x</li></ul>", keep) is not None


def test_hidden_without_key_or_module(client, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    _account(client)
    assert 'id="aifix"' not in client.get("/poczta/nowa").text
    r = client.post("/poczta/popraw-tekst", json={"html": "dzien dobry panie"})
    assert r.json()["ok"] is False
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    assert 'id="aifix"' in client.get("/poczta/nowa").text
    from app import features
    from app.db import SessionLocal
    from app.models import Organisation

    with SessionLocal() as db:
        for org in db.scalars(sa.select(Organisation)).all():
            features.set_enabled(db, org, "poprawki_ai", False)
        db.commit()
    assert 'id="aifix"' not in client.get("/poczta/nowa").text
    assert client.post("/poczta/popraw-tekst", json={"html": "dzien dobry panie"}).status_code == 404


def test_fix_counts_and_does_not_store_content(client, key, monkeypatch):
    from app import ai_text
    from app.db import SessionLocal
    from app.models import AiTextFix, MailMessage

    calls = []
    monkeypatch.setattr(ai_text, "call_model", _fake(calls, text=lambda t: t.replace("dzien dobry", "Dzień dobry")))
    r = client.post("/poczta/popraw-tekst", json={"html": '<div>dzien dobry, faktura {numer} <a href="https://p.pl/x">tu</a></div>'})
    j = r.json()
    assert j["ok"] and j["html"].startswith("<p>Dzień dobry") and '<a href="https://p.pl/x">tu</a>' in j["html"]
    assert j["left"] == 199
    assert calls[0]["cfg"]["model"] == "claude-haiku-5-5" and "https://" not in calls[0]["text"]
    with SessionLocal() as db:
        row = db.scalars(sa.select(AiTextFix)).one()
        assert row.ok and row.input_tokens == 900 and row.output_tokens == 450
        assert str(row.cost_usd) == "0.000315"  # 900 x 0,10 $ + 450 x 0,50 $ za 1 mln tokenow
        cols = {c.name for c in AiTextFix.__table__.columns}
        assert not cols & {"text", "body", "html", "question", "answer"}  # tresci maila nie zapisujemy
        assert db.scalar(sa.select(sa.func.count()).select_from(MailMessage)) == 0  # nic nie wyslane


def test_bad_answer_is_rejected_and_not_counted(client, key, monkeypatch):
    from app import ai_text

    monkeypatch.setattr(ai_text, "call_model", _fake([], text="Dzień dobry, bez linku."))
    j = client.post("/poczta/popraw-tekst", json={"html": 'dzien dobry <a href="https://p.pl">tu</a>'}).json()
    assert j["ok"] is False and "niczego nie zmieniłem" in j["error"]
    monkeypatch.setattr(ai_text, "call_model", _fake([], stop="refusal"))
    assert client.post("/poczta/popraw-tekst", json={"html": "dzien dobry panie prezesie"}).json()["ok"] is False
    assert ai_text.settings()["limit"] == 200
    from app.db import SessionLocal

    with SessionLocal() as db:
        from app.models import Organisation
        org = db.scalars(sa.select(Organisation)).first()
        assert ai_text.used_this_month(db, org.id, 1) == 0  # nieudane nie zjadaja limitu


def test_monthly_limit_and_short_text(client, key, monkeypatch):
    from app import ai_text

    monkeypatch.setenv("AI_TEXT_LIMIT", "2")
    calls = []
    monkeypatch.setattr(ai_text, "call_model", _fake(calls))
    assert client.post("/poczta/popraw-tekst", json={"html": "ok"}).json()["ok"] is False  # za krotki
    assert client.post("/poczta/popraw-tekst", json={"html": "x" * 30000}).json()["ok"] is False  # za dlugi
    for _ in range(2):
        assert client.post("/poczta/popraw-tekst", json={"html": "dzien dobry panie prezesie"}).json()["ok"]
    j = client.post("/poczta/popraw-tekst", json={"html": "dzien dobry panie prezesie"}).json()
    assert j["ok"] is False and j["left"] == 0 and "limit" in j["error"]
    assert len(calls) == 2  # po limicie nie wolamy API


def test_month_starts_in_warsaw_time():
    from app import ai_text

    start = ai_text._month_start()
    assert start.day in (1, 28, 29, 30, 31) and start.minute == 0


def test_limit_is_per_user_and_organisation(client, key):
    from app import ai_text
    from app.db import SessionLocal
    from app.models import AiTextFix, Company, Organisation

    with SessionLocal() as db:
        org = db.scalars(sa.select(Organisation)).first()
        other = Organisation(name="Obca")
        db.add(other)
        db.flush()
        comp = db.scalars(sa.select(Company)).first()
        for oid, uid in ((other.id, 1), (org.id, 2), (org.id, 1)):
            db.add(AiTextFix(organisation_id=oid, company_id=comp.id, user_id=uid, ok=True))
        db.commit()
        assert ai_text.used_this_month(db, org.id, 1) == 1
        assert ai_text.used_this_month(db, other.id, 1) == 1
