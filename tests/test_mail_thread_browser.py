"""Cala rozmowa przy mailu w prawdziwej przegladarce: 1024 / 1280 / 1920, ciemny motyw, iPhone, najwieksze litery.
Po otwarciu odebranego maila widac odnosnik "Cala rozmowa", po kliknieciu sekcja z odebranymi i wyslanymi po kolei,
cytat rozwija sie, "Otworz" przechodzi do odpowiedzi. Przyciski maila (Wroc, Odpowiedz, Usun, Archiwizuj) bez zmian,
nic nie wystaje w bok."""
import json
import os
import socket
import subprocess
import sys
import time

import pytest

from test_list_width import ROOT, _node_playwright

SEED = r'''
import datetime as dt, sys
sys.path.insert(0, sys.argv[1])
from sqlalchemy import select
from app.db import SessionLocal
from app.models import Company, MailAccount, MailMessage
D = dt.datetime
with SessionLocal() as db:
    co = db.scalar(select(Company).order_by(Company.id))
    acc = MailAccount(company_id=co.id, email="info@sygnavo.com", display_name="Sygnavo", imap_host="i", smtp_host="s")
    db.add(acc); db.flush()
    k = "arkadiuszerdmann@icloud.com"
    q = MailMessage(account_id=acc.id, direction="in", subject="Zapytanie", from_addr=k, from_name="Arkadiusz Erdmann",
                    to_addrs="info@sygnavo.com", date=D(2026, 12, 5, 13, 33), message_id="<q@icloud>", seen=True,
                    body_text="Dzień dobry\nW jaki sposób mogę moją pocztę gmail umieścić czy zintegrować z programami państwa\nPozdrawiam\nAleksandra\nWysłane z iPhone'a")
    a = MailMessage(account_id=acc.id, direction="out", subject="Re: Zapytanie", from_addr="info@sygnavo.com", from_name="Sygnavo",
                    to_addrs=k, date=D(2026, 12, 5, 14, 25), message_id="<a@gmail>", seen=True,
                    body_text="Dzień dobry,\n\npocztę Gmail podłączysz w kilka minut i potem odbierasz i wysyłasz maile prosto z Sygnavo. "
                              "Bardzo-długi-adres-bez-spacji-https://sygnavo.com/pomoc/poczta-skrzynki.html?utm_source=mail&utm_medium=odpowiedz&x=1234567890\n\n"
                              "Pozdrawiam\nSygnavo\n\nOn Sat, Dec 05, 2026 01:33 PM, Arkadiusz Erdmann <\narkadiuszerdmann@icloud.com> wrote:\n\n"
                              "> Dzień dobry\n> W jaki sposób mogę moją pocztę gmail umieścić\n")
    c = MailMessage(account_id=acc.id, direction="in", subject="Re: Zapytanie", from_addr=k, from_name="Arkadiusz Erdmann",
                    to_addrs="info@sygnavo.com", date=D(2026, 12, 5, 15, 2), message_id="<c@icloud>", in_reply_to="<a@gmail>",
                    seen=True, body_text="Dziękuję, działa!\n\nW dniu 05.12.2026 14:25 Sygnavo <info@sygnavo.com> napisał(a):\n> Dzień dobry,")
    db.add_all([q, a, c]); db.commit()
    print(q.id, a.id, c.id)
'''


@pytest.mark.skipif(not _node_playwright(), reason="brak node + playwright")
def test_conversation_in_browser(tmp_path):
    import httpx
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = dict(os.environ, DATABASE_URL=f"sqlite:///{tmp_path / 'w.db'}", ADMIN_PASSWORD="test-haslo")
    env.pop("TEST_PANEL", None)
    srv = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(port)], cwd=ROOT, env=env,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f"http://127.0.0.1:{port}"
    try:
        for _ in range(100):
            try:
                httpx.get(base + "/login", timeout=1)
                break
            except httpx.HTTPError:
                time.sleep(0.2)
        seed = subprocess.run([sys.executable, "-c", SEED, str(ROOT)], cwd=ROOT, env=env, capture_output=True, text=True,
                              timeout=120)
        assert seed.returncode == 0, seed.stderr
        qid, aid, cid = (int(x) for x in seed.stdout.split())
        res = subprocess.run(["node", str(ROOT / "tests" / "js" / "mail_thread.js"), base, "test-haslo", str(qid), str(aid),
                              os.environ.get("THREAD_SHOTS", "")], cwd=ROOT / "tests" / "js", capture_output=True,
                             text=True, timeout=300)
        assert res.returncode == 0, res.stderr
        out = json.loads(res.stdout)
    finally:
        srv.terminate()
        srv.wait(10)
    for name, r in out.items():
        assert not r["errors"], (name, r["errors"])
        o = r["opened"]
        # przyciski maila bez zmian (kolory wlasciciela)
        assert o["back"]["bg"] == "rgb(37, 99, 235)" or o["back"]["bg"].startswith("rgb("), (name, o["back"])
        assert o["reply"]["bg"] == "rgb(22, 163, 74)" and o["del"]["bg"] == "rgb(220, 38, 38)" and o["arch"], (name, o)
        assert o["jump"] == "💬 Cała rozmowa: 3 wiadomości" and o["jumpVisible"], (name, o["jump"])
        assert [m["dir"] for m in o["msgs"]] == ["Odebrany", "Wysłany", "Odebrany"], (name, o["msgs"])
        assert [m["cur"] for m in o["msgs"]] == [True, False, False] and [m["open"] for m in o["msgs"]] == [False, True, True]
        assert "Dziękuję, działa!" == o["msgs"][2]["body"], o["msgs"][2]  # bez cytatu
        for st in (o, r["afterJump"], r["reply"]):
            assert st["page"] <= st["vw"], (name, st["page"], st["vw"])          # bez przewijania w bok
            for m in st["msgs"]:
                assert m["l"] >= 0 and m["r"] <= st["vw"], (name, m)
        j = r["afterJump"]
        assert 0 <= j["talkTop"] < j["vh"] / 2, (name, j["talkTop"], j["vh"])  # po kliknieciu rozmowa na ekranie
        assert r["quoteOpen"]["open"] and r["quoteOpen"]["visible"] and r["quoteOpen"]["text"].startswith("On Sat"), r["quoteOpen"]
        rp = r["reply"]
        assert rp["url"] == f"/poczta/{aid}" and [m["cur"] for m in rp["msgs"]] == [False, True, False], (name, rp)
    assert out["duze-1280"]["opened"]["fs"] != out["1280"]["opened"]["fs"]
