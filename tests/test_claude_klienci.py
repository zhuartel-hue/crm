"""Polaczenie z Claude (MCP), OAuth i klucze API widziane oczami KLIENTA Sygnavo (5.12.2026).

Zasada wlasciciela: zaden klient nie moze zobaczyc zadnych danych innego klienta ani Margot/ARI.
Ten test laczy Claude dokladnie tak, jak zrobi to klient: jego wlasciciel loguje sie, przechodzi zgode OAuth
(/oauth/register -> /oauth/authorize -> /oauth/token z PKCE), a potem token wywoluje KAZDE narzedzie MCP i KAZDY
adres REST API z firmami i id dwoch innych organizacji:
- organizacji platformy (Margot/ARI, pierwsza organizacja) z rekordem w kazdej tabeli (tekst ZPLAT),
- obcej organizacji klienta z rekordem w kazdej tabeli (tekst TAJNE),
a odpowiedzi nie moga zawierac ani jednego ich znaku i nic u nich nie moze sie zmienic.
Do tego: token bez organizacji, role bez prawa do polaczenia, cofanie, plan bez modulu "api".
"""
from __future__ import annotations

import base64
import hashlib
import re
import secrets
from urllib.parse import parse_qs, urlparse

import sqlalchemy as sa
from fastapi.testclient import TestClient

from tests.test_isolation_all_routes import GLOBAL_TABLES, OBCY_ID, _routes, _seed_foreign_org, _value

PLAT_ID = 900101  # rekordy organizacji platformy (Margot/ARI)
PLAT_MARK = "ZPLAT"
MARKS = ("TAJNE", PLAT_MARK, "TAJNE-BAJTY", "ZPLAT-BAJTY")
REDIRECT = "https://claude.ai/api/mcp/auth_callback"


def _seed_platform_rows(db) -> list[int]:
    """Rekord w kazdej tabeli danych klienta dla pierwszej firmy organizacji platformy (id PLAT_ID, tekst ZPLAT)."""
    from app.db import Base
    from app.models import Company

    from app import password as pw
    from app.models import User

    plat = db.scalars(sa.select(Company).order_by(Company.id)).all()
    first = plat[0]
    db.add(User(id=PLAT_ID, organisation_id=first.organisation_id, login="plat-zplat", role="handlowiec",
                password_hash=pw.hash_password("plat-haslo-123")))
    db.flush()
    conn = db.connection()
    for table in Base.metadata.sorted_tables:
        if table.name in GLOBAL_TABLES:
            continue
        row = {}
        for col in table.columns:
            if col.name == "id":
                row["id"] = PLAT_ID
                continue
            if any(fk.column.table is table for fk in col.foreign_keys):
                row[col.name] = None
                continue
            if col.name == "company_id":
                row[col.name] = first.id
                continue
            if col.name == "organisation_id":
                row[col.name] = first.organisation_id
                continue
            if col.nullable and not col.foreign_keys and not isinstance(col.type, sa.String):
                continue
            if col.foreign_keys:
                target = next(iter(col.foreign_keys)).column.table.name
                row[col.name] = {"companies": first.id, "organisations": first.organisation_id}.get(target, PLAT_ID)
                continue
            v = _value(col)
            if isinstance(v, str):
                v = PLAT_MARK[:len(v)]
            elif isinstance(v, bytes):
                v = b"ZPLAT-BAJTY"
            if v is not None:
                row[col.name] = v
        conn.execute(table.insert().values(**row))
    db.commit()
    return [c.id for c in plat]


def _client_org(db, plan: str = "biznes") -> dict:
    """Organizacja klienta A: jedna firma, wlasciciel i trzy konta z ograniczona rola."""
    from app import password as pw
    from app.models import Company, Contractor, Organisation, User

    org = Organisation(name="Klient A", plan=plan)
    db.add(org)
    db.flush()
    comp = Company(organisation_id=org.id, short_name="KlientA", name="KLIENT A SP. Z O.O.", nip="5213017228")
    db.add(comp)
    db.flush()
    db.add(Contractor(company_id=comp.id, name="Mój kontrahent A", nip="7010001454"))
    for login, role in (("klient-a", "wlasciciel"), ("recepcja-a", "recepcja"), ("handel-a", "handlowiec"),
                        ("ksieg-a", "ksiegowosc"), ("magazyn-a", "magazyn")):
        db.add(User(organisation_id=org.id, login=login, role=role, password_hash=pw.hash_password("haslo-klienta-1")))
    db.commit()
    return {"org": org.id, "company": comp.id}


def _login(c, login):
    r = c.post("/login", data={"login": login, "password": "haslo-klienta-1"}, follow_redirects=False)
    assert r.status_code == 303 and "/login" not in r.headers.get("location", ""), r.text[:300]


def _pkce():
    verifier = secrets.token_urlsafe(40)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return verifier, challenge


def _register(c) -> str:
    r = c.post("/oauth/register", json={"client_name": "Claude", "redirect_uris": [REDIRECT]})
    assert r.status_code == 201, r.text
    return r.json()["client_id"]


def _authorize_params(client_id, challenge, scope="read write issue"):
    return {"response_type": "code", "client_id": client_id, "redirect_uri": REDIRECT, "code_challenge": challenge,
            "code_challenge_method": "S256", "state": "st-1", "scope": scope, "resource": "http://testserver/mcp"}


def _connect(c, scopes=("read", "write", "issue")) -> tuple[dict, str]:
    """Pelne polaczenie Claude jak u klienta. Zwraca (odpowiedz /oauth/token, HTML strony zgody)."""
    client_id = _register(c)
    verifier, challenge = _pkce()
    params = _authorize_params(client_id, challenge)
    page = c.get("/oauth/authorize", params=params, follow_redirects=False)
    assert page.status_code == 200, page.text[:300]
    form = {k: params[k] for k in ("client_id", "redirect_uri", "state", "code_challenge", "resource")}
    r = c.post("/oauth/authorize", data={**form, "scope": list(scopes), "decision": "allow"}, follow_redirects=False)
    assert r.status_code == 303, r.text[:300]
    loc = urlparse(r.headers["location"])
    assert loc.netloc == "claude.ai"
    q = parse_qs(loc.query)
    assert q["state"] == ["st-1"]
    tok = c.post("/oauth/token", data={"grant_type": "authorization_code", "client_id": client_id, "code": q["code"][0],
                                        "redirect_uri": REDIRECT, "code_verifier": verifier})
    assert tok.status_code == 200, tok.text
    return tok.json(), page.text


def _mcp(c, token, name, args, id_=1):
    msg = {"jsonrpc": "2.0", "id": id_, "method": "tools/call", "params": {"name": name, "arguments": args}}
    return c.post("/mcp", json=msg, headers={"Authorization": f"Bearer {token}"})


def _foreign_state(db, foreign_company_ids) -> dict:
    """Wszystkie rekordy firm innych organizacji (platformy i obcej): liczby i wartosci, do porownania po testach."""
    from app.db import Base

    out = {}
    for table in Base.metadata.sorted_tables:
        if table.name in ("app_settings", "oauth_clients", "alembic_version"):
            continue
        cols = table.c
        if "company_id" in cols:
            cond = cols.company_id.in_(foreign_company_ids)
        elif "id" in cols:
            cond = cols.id.in_((OBCY_ID, PLAT_ID))
        else:
            continue
        rows = db.execute(sa.select(table).where(cond)).mappings().all()
        out[table.name] = sorted(
            (repr(sorted((k, str(v)) for k, v in r.items()
                         if k not in ("updated_at", "last_login_at", "last_used_at"))) for r in rows))
    return out


def _leak(text: str, foreign_names) -> str | None:
    for m in MARKS:
        if m in text:
            return m
    for n in foreign_names:
        if n and n in text:
            return n
    return None


def _setup():
    from app.db import SessionLocal
    from app.models import Company

    with SessionLocal() as db:
        _seed_foreign_org(db)
        plat_ids = _seed_platform_rows(db)
        a = _client_org(db)
        plat = db.scalars(sa.select(Company).where(Company.id.in_(plat_ids))).all()
        # Nazwy, ktorych klient nigdy nie moze zobaczyc (pelne nazwy firm platformy i obcej). NIP-ow nie ma tu,
        # bo test sam je podaje jako "company" i odpowiedz "Nie rozpoznaję firmy '<NIP>'" tylko je powtarza
        # (ta sama odpowiedz co dla dowolnego nieznanego NIP-u, wiec nie zdradza, ze taka firma jest w Sygnavo).
        names = [c.name for c in plat] + ["OBCA TAJNE"]
        companies = ([c.short_name for c in plat] + [str(c.id) for c in plat] + [c.nip for c in plat if c.nip]
                     + ["ObcaT", str(OBCY_ID), "1111111111"])
        state = _foreign_state(db, plat_ids + [OBCY_ID])
    return a, plat_ids, names, companies, state


def _args(schema: dict, company, rid) -> dict:
    out = {}
    for name, prop in (schema.get("properties") or {}).items():
        t = prop.get("type")
        if name == "company":
            out[name] = company
        elif t == "integer":
            out[name] = rid
        elif t == "object":
            out[name] = _args(prop, company, rid)
        elif t == "array":
            out[name] = [{"name": "x", "quantity": 1, "unit_price": "1", "product_id": rid}]
        elif t == "string" and name not in ("to",):
            out[name] = str(rid)
        elif name == "to":
            out[name] = "test@example.com"
    return out


def test_client_connects_claude_and_sees_only_own_firm(client):
    """Klient laczy Claude jak w zyciu i wywoluje kazde narzedzie z firmami i id innych organizacji."""
    from app.db import SessionLocal
    from app.main import app
    from app.mcp_server import TOOLS
    from app.models import ApiToken

    a, plat_ids, names, companies, before = _setup()
    with TestClient(app) as c:
        _login(c, "klient-a")
        tok, consent = _connect(c)
        # Strona zgody: tylko firma klienta, nic z innych organizacji.
        assert "KlientA" in consent
        assert _leak(consent, names) is None, "Strona zgody pokazuje cudze dane"
        assert "obu firm" not in consent
        token = tok["access_token"]
        with SessionLocal() as db:
            row = db.scalar(sa.select(ApiToken).where(ApiToken.kind == "access").order_by(ApiToken.id.desc()))
            assert row.organisation_id == a["org"], "token nie jest przypiety do organizacji klienta"

        listed = c.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                        headers={"Authorization": f"Bearer {token}"}).json()["result"]["tools"]
        listed_names = {t["name"] for t in listed}
        assert "list_companies" in listed_names and "issue_invoice" in listed_names

        comp = _mcp(c, token, "list_companies", {}).json()["result"]["structuredContent"]["companies"]
        assert [x["short_name"] for x in comp] == ["KlientA"]

        st = _mcp(c, token, "system_status", {}).json()["result"]
        assert st["isError"] and "właściciel platformy" in st["content"][0]["text"]

        leaks, errors = [], []
        n = 0
        for tool in TOOLS:
            for company in companies + ["KlientA"]:
                for rid in (OBCY_ID, PLAT_ID, *plat_ids):
                    args = _args(tool.schema, company, rid)
                    if tool.name == "send_email":
                        args["dry_run"] = True
                    n += 1
                    r = _mcp(c, token, tool.name, args, n)
                    if r.status_code >= 500:
                        errors.append(f"{tool.name} {company} {rid}: {r.status_code}")
                        continue
                    hit = _leak(r.text, names)
                    if hit:
                        leaks.append(f"{tool.name} company={company} id={rid}: '{hit}' w {r.text[:160]}")
        assert not leaks, "Klient widzi cudze dane przez Claude:\n" + "\n".join(leaks[:20])
        assert not errors, "Bledy serwera:\n" + "\n".join(errors[:20])

    with SessionLocal() as db:
        after = _foreign_state(db, plat_ids + [OBCY_ID])
    changed = [t for t in before if before[t] != after.get(t)]
    assert not changed, "Klient zmienil cudze dane przez Claude: " + ", ".join(changed)


def test_client_api_key_sees_only_own_firm(client):
    """Klucz API utworzony przez klienta na stronie Dostep dla Claude: kazdy adres REST z cudzymi firmami i id."""
    from app.db import SessionLocal
    from app.main import app

    a, plat_ids, names, companies, before = _setup()
    with TestClient(app) as c:
        _login(c, "klient-a")
        r = c.post("/dostep/klucz", data={"name": "skrypt", "scope": ["read", "write", "issue"]}, follow_redirects=True)
        key = re.search(r"(crm_key_[A-Za-z0-9_\-]+)", r.text).group(1)
        page = c.get("/dostep").text
        assert _leak(page, names) is None, "Strona Dostep dla Claude pokazuje cudze dane"
        h = {"Authorization": f"Bearer {key}"}
        assert [x["short_name"] for x in c.get("/api/v1/companies", headers=h).json()["companies"]] == ["KlientA"]
        leaks, errors = [], []
        for method in ("GET", "POST"):
            for path in _routes(method):
                if not path.startswith("/api/"):
                    continue
                for rid in (OBCY_ID, PLAT_ID, *plat_ids):
                    url = re.sub(r"\{[^}]+\}", str(rid), path)
                    for company in companies:
                        resp = c.request(method, url, headers=h, params={"company": company, "q": ""},
                                         json={"company": company, "name": "x", "make": "x",
                                               "buyer": {"contractor_id": rid},
                                               "items": [{"name": "x", "unit_price": "1", "product_id": rid}]})
                        if resp.status_code >= 500:
                            errors.append(f"{method} {path} {company}: {resp.status_code}")
                        elif _leak(resp.text, names):
                            leaks.append(f"{method} {path} company={company} id={rid}: {resp.text[:160]}")
        assert not leaks, "Klient widzi cudze dane przez API:\n" + "\n".join(leaks[:20])
        assert not errors, "Bledy serwera:\n" + "\n".join(errors[:20])
    with SessionLocal() as db:
        after = _foreign_state(db, plat_ids + [OBCY_ID])
    changed = [t for t in before if before[t] != after.get(t)]
    assert not changed, "Klient zmienil cudze dane przez API: " + ", ".join(changed)


def test_access_page_and_revoke_only_own(client):
    """Klient widzi i cofa tylko swoje polaczenia; cudze polaczenie (Margot) = 404 i dalej dziala."""
    from app import auth
    from app.db import SessionLocal
    from app.main import app
    from app.models import User

    with SessionLocal() as db:
        a = _client_org(db)
        admin = db.scalar(sa.select(User).where(User.login == "admin"))
        plat_key = auth.create_api_key(db, "PLATFORMA-klucz", ["read"], admin.organisation_id)
        plat_grant = db.scalar(sa.select(auth.ApiToken.grant_id).where(auth.ApiToken.name == "PLATFORMA-klucz"))
    with TestClient(app) as c:
        _login(c, "klient-a")
        tok, _ = _connect(c)
        page = c.get("/dostep").text
        assert "PLATFORMA-klucz" not in page and "Claude" in page
        assert c.post(f"/dostep/{plat_grant}/cofnij", follow_redirects=False).status_code == 404
        assert c.get("/api/v1/companies", headers={"Authorization": f"Bearer {plat_key}"}).status_code == 200
        # wlasne polaczenie: cofniecie odcina token od razu
        h = {"Authorization": f"Bearer {tok['access_token']}"}
        ping = {"jsonrpc": "2.0", "id": 1, "method": "ping"}
        assert c.post("/mcp", json=ping, headers=h).status_code == 200
        with SessionLocal() as db:
            own = db.scalar(sa.select(auth.ApiToken.grant_id).where(auth.ApiToken.organisation_id == a["org"],
                                                                    auth.ApiToken.kind == "refresh"))
        assert c.post(f"/dostep/{own}/cofnij", follow_redirects=False).status_code == 303
        assert c.post("/mcp", json=ping, headers=h).status_code == 401
        r = c.post("/oauth/token", data={"grant_type": "refresh_token", "client_id": "x",
                                          "refresh_token": tok["refresh_token"]})
        assert r.status_code in (400, 401)


def test_limited_roles_cannot_connect_or_create_keys(client):
    """Recepcja, handlowiec, ksiegowosc, magazyn: nie zatwierdza polaczenia z Claude i nie tworzy kluczy API."""
    from app.db import SessionLocal
    from app.main import app
    from app.models import ApiToken

    with SessionLocal() as db:
        _client_org(db)
    for login in ("recepcja-a", "handel-a", "ksieg-a", "magazyn-a"):
        with TestClient(app) as c:
            _login(c, login)
            client_id = _register(c)
            _, challenge = _pkce()
            params = _authorize_params(client_id, challenge)
            assert c.get("/oauth/authorize", params=params, follow_redirects=False).status_code == 403, login
            form = {k: params[k] for k in ("client_id", "redirect_uri", "state", "code_challenge", "resource")}
            r = c.post("/oauth/authorize", data={**form, "scope": ["read"], "decision": "allow"}, follow_redirects=False)
            assert r.status_code == 403, login
            c.post("/dostep/klucz", data={"name": "rola", "scope": ["read"]}, follow_redirects=False)
            assert c.get("/dostep", follow_redirects=False).status_code in (303, 403), login
    with SessionLocal() as db:
        assert db.scalar(sa.select(sa.func.count()).select_from(ApiToken)) == 0


def test_token_without_organisation_is_refused(client):
    """Token bez organizacji nie moze dostac danych pierwszej organizacji (Margot/ARI), jak bylo do 5.12.2026.
    Stare tokeny sprzed etapu B dostaja organizacje przy starcie programu (backfill_token_orgs)."""
    from app import auth
    from app.db import SessionLocal
    from app.models import ApiToken, Organisation

    with SessionLocal() as db:
        key = auth.create_api_key(db, "bez-organizacji", ["read"], None)
    h = {"Authorization": f"Bearer {key}"}
    assert client.get("/api/v1/companies", headers=h).status_code == 401
    ping = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    assert client.post("/mcp", json=ping, headers=h).status_code == 401
    with SessionLocal() as db:
        assert auth.backfill_token_orgs(db) == 1
        first = db.scalar(sa.select(Organisation.id).order_by(Organisation.id))
        assert db.scalar(sa.select(ApiToken.organisation_id).where(ApiToken.name == "bez-organizacji")) == first
    assert client.get("/api/v1/companies", headers=h).status_code == 200


def test_plan_without_api_module_cannot_use_claude(client):
    """Plan bez modulu "API i polaczenie z Claude": brak zgody OAuth, a stary token/klucz nic nie zwraca."""
    from app import auth
    from app.db import SessionLocal
    from app.main import app
    from app.models import Organisation

    with SessionLocal() as db:
        a = _client_org(db, plan="firma")
        key = auth.create_api_key(db, "stary", ["read", "write"], a["org"])
    with TestClient(app) as c:
        _login(c, "klient-a")
        assert c.get("/dostep", follow_redirects=False).status_code == 403  # zakladka ukryta i zamknieta
        client_id = _register(c)
        _, challenge = _pkce()
        r = c.get("/oauth/authorize", params=_authorize_params(client_id, challenge), follow_redirects=False)
        assert r.status_code == 403 and "planie" in r.text
        h = {"Authorization": f"Bearer {key}"}
        assert c.get("/api/v1/companies", headers=h).status_code == 403
        res = _mcp(c, key, "list_companies", {}).json()["result"]
        assert res["isError"] and "planie" in res["content"][0]["text"]
        # modul dokupiony recznie (dodatek API) w Panelu Sygnavo: dziala
        with SessionLocal() as db:
            org = db.get(Organisation, a["org"])
            org.features = "api"
            db.commit()
        assert c.get("/api/v1/companies", headers=h).status_code == 200
        assert c.get("/oauth/authorize", params=_authorize_params(client_id, challenge),
                     follow_redirects=False).status_code == 200


def test_tools_of_disabled_modules_are_closed(client):
    """Auta i Poczta to moduly: bez nich Claude nie widzi i nie uruchamia ich narzedzi."""
    from app import auth
    from app.db import SessionLocal
    from app.models import Organisation

    with SessionLocal() as db:
        a = _client_org(db)
        org = db.get(Organisation, a["org"])
        org.features = "-auta,-poczta"
        db.commit()
        key = auth.create_api_key(db, "k", ["read", "write", "issue"], a["org"])
    h = {"Authorization": f"Bearer {key}"}
    tools = {t["name"] for t in client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                                            headers=h).json()["result"]["tools"]}
    assert not tools & {"search_cars", "create_car", "list_mailboxes", "search_mails", "get_mail", "send_email"}
    assert "list_invoices" in tools
    res = _mcp(client, key, "search_cars", {"company": "KlientA"}).json()["result"]
    assert res["isError"] and "Auta" in res["content"][0]["text"]
    assert client.get("/api/v1/cars", headers=h, params={"company": "KlientA"}).status_code == 403


def test_disabled_user_session_cannot_approve(client):
    """Wylaczone konto z otwarta sesja nie zatwierdzi polaczenia (/oauth/ jest poza middleware logowania)."""
    from app.db import SessionLocal
    from app.main import app
    from app.models import User

    with SessionLocal() as db:
        _client_org(db)
    with TestClient(app) as c:
        _login(c, "klient-a")
        with SessionLocal() as db:
            u = db.scalar(sa.select(User).where(User.login == "klient-a"))
            u.active = False
            db.commit()
        client_id = _register(c)
        _, challenge = _pkce()
        params = _authorize_params(client_id, challenge)
        r = c.get("/oauth/authorize", params=params, follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == "/login"
        form = {k: params[k] for k in ("client_id", "redirect_uri", "state", "code_challenge", "resource")}
        assert c.post("/oauth/authorize", data={**form, "decision": "allow"}, follow_redirects=False).status_code == 401
