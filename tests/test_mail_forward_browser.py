"""Przekaz dalej w prawdziwej przegladarce (komputer, ciemny motyw, iPhone): biale tlo przycisku, menu
"z zalacznikami / bez", formularz z podpowiedziami odbiorcy, ekran po wyslaniu, karta kontrahenta; pozostale
przyciski maila (Wroc, Odpowiedz, Usun, Archiwizuj) bez zmian. Wysylka idzie do atrapy SMTP (zaden mail nie wychodzi)."""
import json
import os
import socket
import subprocess
import sys
import time

import pytest

from test_list_width import ROOT, _node_playwright

SERVER = r'''
import sys, uvicorn
sys.path.insert(0, sys.argv[1])
from app.mail import service
SENT = []
class Fake:
    def __init__(self, acc): pass
    def send_message(self, msg):
        SENT.append(msg)
        open(sys.argv[3], "a").write(msg["To"] + "|" + ",".join(p.get_filename() or "" for p in msg.iter_attachments()) + "\n")
    def quit(self): pass
class FakeImap:
    def __init__(self, *a, **k): raise OSError("brak IMAP w tescie")
service.smtp_factory = Fake
service.imap_factory = FakeImap
uvicorn.run("app.main:app", port=int(sys.argv[2]), log_level="warning")
'''

PNG = "iVBORw0KGgoAAAANSUhEUgAAABQAAAAUCAIAAAAC64paAAAAGklEQVR4nGO4o6ZGNmIY1TyqeVTzqOaB1QwAbsXOkJeAgPAAAAAASUVORK5CYII="

SEED = r'''
import base64, datetime as dt, sys
sys.path.insert(0, sys.argv[1])
from sqlalchemy import select
from app.db import SessionLocal
from app.models import Company, Contact, Contractor, MailAccount, MailAttachment, MailMessage
PNG = sys.argv[2]
with SessionLocal() as db:
    co = db.scalar(select(Company).order_by(Company.id))
    acc = MailAccount(company_id=co.id, email="info@ipkam.pl", display_name="ipkam.pl", imap_host="imap.test", smtp_host="smtp.test")
    db.add(acc)
    c = Contractor(company_id=co.id, name="Hurtownia Dostawa Śląsk", email="jan@dostawca.test")
    db.add(c); db.flush()
    db.add(Contact(company_id=co.id, contractor_id=c.id, first_name="Jan", last_name="Dostawca", email="jan@dostawca.test"))
    m = MailMessage(account_id=acc.id, direction="in", folder="INBOX", subject="Zamówienie 15 – kable i złączki",
                    from_addr="jan@dostawca.test", from_name="Jan Dostawca", to_addrs="info@ipkam.pl", seen=True,
                    date=dt.datetime(2026, 12, 1, 9, 30), contractor_id=c.id,
                    body_text="Dzień dobry,\nw załączniku zamówienie na grudzień.\n\nPozdrawiam\nJan",
                    body_html='<p><b>Dzień dobry</b>,<br>w załączniku zamówienie na grudzień.</p><p>Pozdrawiam<br>Jan</p>'
                              '<img id="logo-jan" src="cid:logo-jan@dostawca" width="20" height="20">'
                              '<p><img id="wide" src="cid:wide@dostawca" width="600" height="352" style="height:352px"></p>'
                              '<p><img id="spacer" src="cid:wide@dostawca" width="600" height="2"></p>')
    m.attachments.append(MailAttachment(filename="zamowienie-15.pdf", content_type="application/pdf", size=4, data=b"%PDF"))
    m.attachments.append(MailAttachment(filename="logo.png", content_type="image/png", inline=True, content_id="logo-jan@dostawca",
                                        data=base64.b64decode(PNG), size=70))
    def png(w, h):
        import struct, zlib
        raw = b"".join(b"\x00" + b"\x25\x63\xeb" * w for _ in range(h))
        ch = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
        return (b"\x89PNG\r\n\x1a\n" + ch(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                + ch(b"IDAT", zlib.compress(raw)) + ch(b"IEND", b""))
    big = png(600, 352)
    m.attachments.append(MailAttachment(filename="zdjecie.png", content_type="image/png", inline=True, content_id="wide@dostawca",
                                        data=big, size=len(big)))
    db.add(m); db.commit()
    print(m.id, c.id)
'''


@pytest.mark.skipif(not _node_playwright(), reason="brak node + playwright")
def test_forward_in_browser(tmp_path):
    import httpx
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = dict(os.environ, DATABASE_URL=f"sqlite:///{tmp_path / 'w.db'}", ADMIN_PASSWORD="test-haslo")
    env.pop("TEST_PANEL", None)
    sent = tmp_path / "sent.txt"
    srv = subprocess.Popen([sys.executable, "-c", SERVER, str(ROOT), str(port), str(sent)], cwd=ROOT, env=env,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f"http://127.0.0.1:{port}"
    try:
        for _ in range(100):
            try:
                httpx.get(base + "/login", timeout=1)
                break
            except httpx.HTTPError:
                time.sleep(0.2)
        seed = subprocess.run([sys.executable, "-c", SEED, str(ROOT), PNG], cwd=ROOT, env=env, capture_output=True,
                              text=True, timeout=120)
        assert seed.returncode == 0, seed.stderr
        mid, cid = seed.stdout.split()
        shots = os.environ.get("FWD_SHOTS", "")
        res = subprocess.run(["node", str(ROOT / "tests" / "js" / "mail_forward.js"), base, "test-haslo", mid, cid, shots],
                             cwd=ROOT / "tests" / "js", capture_output=True, text=True, timeout=240)
        assert res.returncode == 0, res.stderr
        out = json.loads(res.stdout)
    finally:
        srv.terminate()
        srv.wait(10)
    white = "rgb(255, 255, 255)"
    for name, r in out.items():
        assert not r["errors"], (name, r["errors"])
        bf = r["before"]
        assert bf["fwd"]["bg"] == white, (name, bf)                       # biale tlo, takze w ciemnym motywie
        assert bf["fwd"]["fg"] == "rgb(17, 24, 39)", (name, bf)           # ciemny, czytelny tekst
        assert bf["reply"]["bg"] == "rgb(22, 163, 74)" and bf["del"]["bg"] == "rgb(220, 38, 38)", (name, bf)  # bez zmian
        assert bf["arch"] and bf["back"], (name, bf)
        assert bf["fwd"]["h"] == bf["reply"]["h"], (name, bf)             # ta sama wysokosc co Odpowiedz
        assert bf["page"] <= bf["vw"], (name, bf)                         # bez przewijania w bok
        assert r["menu"]["visible"] and r["menu"]["items"] == ["📎 Z załącznikami (1)", "Bez załączników"], (name, r["menu"])
        assert 0 <= r["menu"]["l"] and r["menu"]["r"] <= r["menu"]["vw"], (name, r["menu"])
        assert r["menuHit"], name                                          # menu nad trescia, nic go nie zaslania
        assert r["menuAfterOutside"] is False, name
        cp = r["compose"]
        assert cp["h1"] == "Przekaż dalej" and cp["subject"] == "Fwd: Zamówienie 15 – kable i złączki", (name, cp)
        assert cp["to"] == "" and cp["from"].endswith("info@ipkam.pl") or "info@ipkam.pl" in cp["from"], (name, cp)
        assert cp["atts"] == [True] and cp["quote"] and cp["page"] <= cp["vw"], (name, cp)
        assert any("Dostawa" in s or "dostawca" in s for s in r["suggest"]), (name, r["suggest"])  # podpowiedzi odbiorcy
        assert cp["frame"]["text"] and "Dzień dobry" in cp["frame"]["text"], (name, cp)  # podglad z wygladem oryginalu
        assert cp["frame"]["img"] == 20 and cp["frame"]["h"] > 60, (name, cp)            # obrazek z tresci widoczny
        for where in (r["viewImgs"], cp["frame"]["imgs"]):   # obrazek zwezony do ekranu zachowuje proporcje (600x352)
            wd, sp = where["wide"], where["spacer"]
            assert wd["w"] > 0 and abs(wd["h"] / wd["w"] - 352 / 600) < 0.03, (name, where)
            assert sp["h"] <= 3, (name, where)                                         # odstep zostaje maly
            if name == "iphone":
                assert wd["w"] < 400, (name, where)
        assert r["early"]["h"] > 150, (name, r["early"])  # ramka ma wysokosc tresci zanim pobiora sie obrazki
    k = out["komputer"]
    assert k["errorAtts"] == [True], k["errorAtts"]                        # po bledzie zalacznik dalej zaznaczony
    assert "Przekazano do szef@firma.test" in k["after"]["text"], k["after"]
    assert sent.read_text().strip().split("\n")[0] == "szef@firma.test|zamowienie-15.pdf"
    assert k["card"]["fwd"]["bg"] == white and k["card"]["fwd"]["h"] == k["card"]["reply"]["h"], k["card"]
    assert [x["hit"] for x in k["cardMenu"]] == [True, True], k["cardMenu"]  # menu na karcie nie jest uciete
    assert k["cardCompose"]["h1"] == "Przekaż dalej" and k["cardCompose"]["atts"] == 0, k["cardCompose"]
    assert "zal=0" in k["cardCompose"]["url"] and "wroc=/kontrahenci/" in k["cardCompose"]["url"], k["cardCompose"]
    # blad wysylki (brak odbiorcy): formularz zostaje z danymi i z powrotem na karte; potem wysylka wraca na karte
    assert "Podaj adres odbiorcy" in k["cardError"]["text"] and k["cardError"]["back"] == f"/kontrahenci/{cid}", k["cardError"]
    assert k["cardSent"]["url"] == f"/kontrahenci/{cid}" and "Przekazano do anna@firma.test" in k["cardSent"]["text"], k["cardSent"]
    assert sent.read_text().strip().split("\n")[-1] == "anna@firma.test|"
