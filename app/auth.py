"""Dostep z zewnatrz: OAuth 2.1 dla konektora Claude (MCP) i stale klucze API.

Przeplyw dla Claude: Claude rejestruje sie (/oauth/register), wysyla Cie na /oauth/authorize,
logujesz sie do programu i zatwierdzasz uprawnienia, Claude wymienia kod na token (/oauth/token, PKCE).
W bazie trzymamy tylko skroty SHA-256 tokenow.
"""
from __future__ import annotations

import base64
import datetime as dt
import hashlib
import json
import secrets
from urllib.parse import urlencode, urlparse

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import config, tenancy
from .db import get_db
from .models import SCOPES, ApiToken, AuthCode, Company, OAuthClient, Organisation

ACCESS_TTL = dt.timedelta(hours=1)
REFRESH_TTL = dt.timedelta(days=60)
CODE_TTL = dt.timedelta(minutes=5)

router = APIRouter()


def now() -> dt.datetime:
    return dt.datetime.now(dt.UTC).replace(tzinfo=None)


def sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def base_url(request: Request) -> str:
    if config.PUBLIC_URL:
        return config.PUBLIC_URL.rstrip("/")
    return str(request.base_url).rstrip("/")


def normalize_scopes(requested: str | None, allowed=None) -> list[str]:
    allowed = allowed or list(SCOPES)
    scopes = [s for s in (requested or "").split() if s in SCOPES and s in allowed]
    return scopes or ["read"]


# --- tokeny -------------------------------------------------------------------


def issue_tokens(db: Session, client: OAuthClient, scopes: list[str], grant_id: str | None = None,
                 organisation_id: int | None = None) -> dict:
    grant_id = grant_id or secrets.token_hex(8)
    access = "crm_at_" + secrets.token_urlsafe(32)
    refresh = "crm_rt_" + secrets.token_urlsafe(32)
    scope_str = " ".join(scopes)
    db.add(ApiToken(kind="access", token_hash=sha(access), name=client.name, client_id=client.client_id,
                    grant_id=grant_id, scopes=scope_str, expires_at=now() + ACCESS_TTL, organisation_id=organisation_id))
    db.add(ApiToken(kind="refresh", token_hash=sha(refresh), name=client.name, client_id=client.client_id,
                    grant_id=grant_id, scopes=scope_str, expires_at=now() + REFRESH_TTL, organisation_id=organisation_id))
    db.commit()
    return {"access_token": access, "token_type": "Bearer", "expires_in": int(ACCESS_TTL.total_seconds()),
            "refresh_token": refresh, "scope": scope_str}


def create_api_key(db: Session, name: str, scopes: list[str], organisation_id: int | None = None) -> str:
    key = "crm_key_" + secrets.token_urlsafe(32)
    db.add(ApiToken(kind="key", token_hash=sha(key), name=name or "Klucz API", grant_id=secrets.token_hex(8),
                    scopes=" ".join(scopes), organisation_id=organisation_id))
    db.commit()
    return key


def revoke_grant(db: Session, grant_id: str) -> None:
    for t in db.scalars(select(ApiToken).where(ApiToken.grant_id == grant_id)):
        t.revoked = True
    db.commit()


PLAN_MSG = ("Połączenie z Claude i API nie jest włączone w planie Sygnavo tej firmy. "
            "Właściciel może zmienić plan w Ustawienia → Plan i płatność.")
READONLY_MSG = ("W obecnym planie połączenie z Claude i API działa tylko do odczytu. "
                "Żeby coś dodać lub zmienić, zmień plan w Ustawienia → Plan i płatność.")


def api_mode(org: Organisation | None) -> str | None:
    """Co wolno przez Claude/API wedlug planu organizacji (modul "api", app/features.py):
    "full" = modul wlaczony, "read" = modul tylko do odczytu (po okresie probnym), None = brak modulu.
    Wczesniej /mcp i /api/v1 nie sprawdzaly planu: klient bez modulu mogl polaczyc Claude, wpisujac adres."""
    from . import features

    if org is None:
        return None
    if features.enabled(org, "api"):
        return "full"
    if "api" in features.readonly_keys(org):
        return "read"
    return None


class Principal:
    def __init__(self, token: ApiToken, organisation_id: int | None = None, org: Organisation | None = None,
                 mode: str | None = "full"):
        self.token = token
        self.organisation_id = organisation_id
        self.org = org
        self.mode = mode
        self.scopes = set(token.scope_list)
        who = token.name or "API"
        self.actor = f"Claude ({who})" if token.kind != "key" else f"API ({who})"

    def require(self, scope: str) -> None:
        if self.mode is None:
            raise PermissionError(PLAN_MSG)
        if scope not in self.scopes:
            raise PermissionError(
                f"Brak uprawnienia „{scope}” ({SCOPES[scope]}). Właściciel może je nadać, łącząc konektor ponownie."
            )
        if self.mode == "read" and scope != "read":
            raise PermissionError(READONLY_MSG)

    def require_module(self, key: str, scope: str) -> None:
        """Narzedzie modulu (np. Auta, Poczta): modul musi byc wlaczony w planie; modul tylko do odczytu = tylko odczyt."""
        from . import features

        if self.org is None or features.enabled(self.org, key):
            return
        label = features.get(key).label if features.get(key) else key
        if scope == "read" and key in features.readonly_keys(self.org):
            return
        raise PermissionError(f"Moduł „{label}” nie jest włączony w planie Sygnavo tej firmy.")


def authenticate(db: Session, request: Request) -> Principal | None:
    header = request.headers.get("authorization", "")
    if not header.lower().startswith("bearer "):
        return None
    token = header[7:].strip()
    row = db.scalar(select(ApiToken).where(ApiToken.token_hash == sha(token)))
    if row is None or row.revoked or row.kind == "refresh":
        return None
    if row.expires_at is not None and row.expires_at < now():
        return None
    org_id = row.organisation_id
    # Token bez organizacji nie nalezy do nikogo: odmowa. Wczesniej dostawal pierwsza organizacje (wlasciciela
    # platformy), czyli kazdy taki token widzialby dane Margot/ARI. Stare tokeny dostaja organizacje przy starcie
    # programu (backfill_token_orgs), zanim to sprawdzenie zacznie dzialac.
    if org_id is None:
        return None
    org = db.get(Organisation, org_id)
    if org is None or org.status != "active":
        return None
    if row.last_used_at is None or now() - row.last_used_at > dt.timedelta(minutes=5):
        row.last_used_at = now()
        db.commit()
    # Reszta tego zapytania widzi tylko firmy organizacji tokenu (app/tenancy.py).
    tenancy.set_scope(db.scalars(select(Company.id).where(Company.organisation_id == org.id)).all())
    return Principal(row, org.id, org, api_mode(org))


def backfill_token_orgs(db: Session) -> int:
    """Tokeny sprzed etapu B (bez organizacji) dostaja pierwsza organizacje, tak jak dotad przy kazdym uzyciu.
    Po tym kolumna nie ma pustych wartosci, a authenticate() odrzuca token bez organizacji."""
    first = db.scalar(select(Organisation.id).order_by(Organisation.id))
    if first is None:
        return 0
    n = 0
    for model in (ApiToken, AuthCode):
        for t in db.scalars(select(model).where(model.organisation_id.is_(None))):
            t.organisation_id = first
            n += 1
    if n:
        db.commit()
    return n


def unauthorized(request: Request) -> JSONResponse:
    meta = f"{base_url(request)}/.well-known/oauth-protected-resource"
    return JSONResponse(
        {"error": "invalid_token", "error_description": "Zaloguj konektor ponownie."},
        status_code=401,
        headers={"WWW-Authenticate": f'Bearer resource_metadata="{meta}"'},
    )


# --- metadane OAuth --------------------------------------------------------------


@router.get("/.well-known/oauth-protected-resource")
@router.get("/.well-known/oauth-protected-resource/mcp")
def protected_resource(request: Request):
    b = base_url(request)
    return {"resource": f"{b}/mcp", "authorization_servers": [b], "scopes_supported": list(SCOPES),
            "bearer_methods_supported": ["header"], "resource_name": "Sygnavo"}


@router.get("/.well-known/oauth-authorization-server")
@router.get("/.well-known/openid-configuration")
def authorization_server(request: Request):
    b = base_url(request)
    return {
        "issuer": b,
        "authorization_endpoint": f"{b}/oauth/authorize",
        "token_endpoint": f"{b}/oauth/token",
        "registration_endpoint": f"{b}/oauth/register",
        "revocation_endpoint": f"{b}/oauth/revoke",
        "response_types_supported": ["code"],
        "grant_types_supported": ["authorization_code", "refresh_token"],
        "code_challenge_methods_supported": ["S256"],
        "token_endpoint_auth_methods_supported": ["none"],
        "scopes_supported": list(SCOPES),
    }


def redirect_allowed(uri: str) -> bool:
    try:
        p = urlparse(uri)
    except ValueError:
        return False
    host = (p.hostname or "").lower()
    if p.scheme == "http" and host in ("localhost", "127.0.0.1"):
        return True
    if p.scheme != "https":
        return False
    return any(host == h or host.endswith("." + h) for h in config.OAUTH_REDIRECT_HOSTS)


@router.post("/oauth/register")
async def register(request: Request, db: Session = Depends(get_db)):
    try:
        body = await request.json()
    except (json.JSONDecodeError, ValueError):
        return JSONResponse({"error": "invalid_client_metadata"}, status_code=400)
    uris = body.get("redirect_uris") or []
    if not uris or not all(isinstance(u, str) and redirect_allowed(u) for u in uris):
        return JSONResponse(
            {"error": "invalid_redirect_uri",
             "error_description": "Dozwolone adresy powrotu: " + ", ".join(config.OAUTH_REDIRECT_HOSTS) + ", localhost."},
            status_code=400,
        )
    client = OAuthClient(client_id="crm_c_" + secrets.token_urlsafe(16),
                         name=str(body.get("client_name") or "Aplikacja")[:200], redirect_uris="\n".join(uris))
    db.add(client)
    db.commit()
    return JSONResponse(
        {"client_id": client.client_id, "client_name": client.name, "redirect_uris": uris,
         "token_endpoint_auth_method": "none", "grant_types": ["authorization_code", "refresh_token"],
         "response_types": ["code"], "client_id_issued_at": int(now().timestamp())},
        status_code=201,
    )


def _client(db: Session, client_id: str) -> OAuthClient | None:
    return db.scalar(select(OAuthClient).where(OAuthClient.client_id == client_id))


def _oauth_error_redirect(redirect_uri: str, state: str | None, error: str) -> RedirectResponse:
    q = {"error": error}
    if state:
        q["state"] = state
    sep = "&" if "?" in redirect_uri else "?"
    return RedirectResponse(f"{redirect_uri}{sep}{urlencode(q)}", status_code=303)


@router.get("/oauth/authorize", response_class=HTMLResponse)
def authorize_form(request: Request, db: Session = Depends(get_db)):
    from .main import render  # unikamy importu cyklicznego

    p = request.query_params
    client = _client(db, p.get("client_id", ""))
    redirect_uri = p.get("redirect_uri", "")
    if client is None or redirect_uri not in client.redirect_uris.splitlines():
        raise HTTPException(400, "Nieznana aplikacja albo niezgodny adres powrotu.")
    if p.get("response_type") != "code" or p.get("code_challenge_method") != "S256" or not p.get("code_challenge"):
        return _oauth_error_redirect(redirect_uri, p.get("state"), "invalid_request")
    if not request.session.get("user") or not _session_valid(request, db):
        request.session["next"] = str(request.url.path) + "?" + str(request.url.query)
        return RedirectResponse("/login", status_code=303)
    if request.session.get("role", "wlasciciel") != "wlasciciel":
        return _refusal("Połączenie z Claude zatwierdza właściciel konta. Poproś właściciela, żeby połączył Claude.")
    mode = _session_api_mode(request, db)
    if mode is None:
        return _refusal(PLAN_MSG)
    requested = normalize_scopes(p.get("scope") or "read write")
    # Strona zgody jest poza middleware (sciezka /oauth/ jest publiczna), wiec zakres organizacji ustawiamy tu:
    # menu i naglowek strony pokazuja tylko firmy zalogowanej organizacji.
    token = tenancy.set_scope(db.scalars(select(Company.id).where(
        Company.organisation_id == request.session.get("org_id"))).all())
    try:
        return render(request, db, "oauth_consent.html", client=client, params=dict(p), scopes=SCOPES,
                      requested=requested, readonly_plan=(mode == "read"))
    finally:
        tenancy.reset_scope(token)


def _refusal(text: str) -> HTMLResponse:
    """Czytelna strona odmowy w przegladarce (zamiast surowego JSON-a), bez zadnych danych firmy."""
    import html

    return HTMLResponse(
        "<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width'>"
        "<title>Połączenie z Claude</title><body style='font-family:system-ui;max-width:36em;margin:3em auto;"
        "padding:0 1em'><h1 style='font-size:22px'>Nie można połączyć Claude</h1>"
        f"<p>{html.escape(text)}</p><p><a href='/'>← Wróć do Sygnavo</a></p>", status_code=403)


def _session_valid(request: Request, db: Session) -> bool:
    """/oauth/ jest poza middleware logowania, wiec konto sprawdzamy tu jak na kazdej stronie: wylaczone konto
    albo zablokowana organizacja nie zatwierdzi polaczenia, a rola i organizacja sa wziete z bazy, nie z ciasteczka."""
    from . import users

    if users.refresh_session(db, request):
        return True
    request.session.clear()
    return False


def _session_api_mode(request: Request, db: Session) -> str | None:
    org_id = request.session.get("org_id")
    if not org_id:
        return None
    org = db.get(Organisation, org_id)
    if org is None or org.status != "active":
        return None
    return api_mode(org)


@router.post("/oauth/authorize")
async def authorize_decide(request: Request, db: Session = Depends(get_db)):
    if not request.session.get("user") or not _session_valid(request, db):
        raise HTTPException(401)
    if request.session.get("role", "wlasciciel") != "wlasciciel":
        raise HTTPException(403, "Połączenie z Claude zatwierdza właściciel organizacji.")
    mode = _session_api_mode(request, db)
    if mode is None:
        raise HTTPException(403, PLAN_MSG)
    form = await request.form()
    client = _client(db, form.get("client_id", ""))
    redirect_uri = form.get("redirect_uri", "")
    if client is None or redirect_uri not in client.redirect_uris.splitlines():
        raise HTTPException(400, "Nieznana aplikacja albo niezgodny adres powrotu.")
    state = form.get("state") or None
    if form.get("decision") != "allow":
        return _oauth_error_redirect(redirect_uri, state, "access_denied")
    scopes = [s for s in form.getlist("scope") if s in SCOPES] or ["read"]
    if "issue" in scopes and "write" not in scopes:
        scopes.append("write")
    if mode == "read":
        scopes = ["read"]
    if not request.session.get("org_id"):
        raise HTTPException(403, PLAN_MSG)
    code = secrets.token_urlsafe(32)
    db.add(AuthCode(code_hash=sha(code), client_id=client.client_id, redirect_uri=redirect_uri,
                    code_challenge=form.get("code_challenge", ""), scopes=" ".join(scopes),
                    resource=form.get("resource", ""), expires_at=now() + CODE_TTL,
                    organisation_id=request.session.get("org_id")))
    db.commit()
    q = {"code": code}
    if state:
        q["state"] = state
    sep = "&" if "?" in redirect_uri else "?"
    return RedirectResponse(f"{redirect_uri}{sep}{urlencode(q)}", status_code=303)


def _token_error(error: str, description: str = "") -> JSONResponse:
    return JSONResponse({"error": error, "error_description": description}, status_code=400,
                        headers={"Cache-Control": "no-store"})


def pkce_ok(verifier: str, challenge: str) -> bool:
    digest = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return secrets.compare_digest(digest, challenge)


@router.post("/oauth/token")
async def token(
    request: Request,
    grant_type: str = Form(...),
    client_id: str = Form(""),
    code: str = Form(""),
    redirect_uri: str = Form(""),
    code_verifier: str = Form(""),
    refresh_token: str = Form(""),
    db: Session = Depends(get_db),
):
    client = _client(db, client_id)
    if client is None:
        return JSONResponse({"error": "invalid_client"}, status_code=401)

    if grant_type == "authorization_code":
        row = db.scalar(select(AuthCode).where(AuthCode.code_hash == sha(code)))
        if row is None or row.used or row.expires_at < now() or row.client_id != client.client_id:
            return _token_error("invalid_grant", "Kod wygasł albo był już użyty.")
        row.used = True
        db.commit()
        if row.redirect_uri != redirect_uri:
            return _token_error("invalid_grant", "Niezgodny adres powrotu.")
        if not code_verifier or not pkce_ok(code_verifier, row.code_challenge):
            return _token_error("invalid_grant", "Błędny code_verifier (PKCE).")
        return JSONResponse(issue_tokens(db, client, row.scopes.split(), organisation_id=row.organisation_id),
                            headers={"Cache-Control": "no-store"})

    if grant_type == "refresh_token":
        row = db.scalar(select(ApiToken).where(ApiToken.token_hash == sha(refresh_token), ApiToken.kind == "refresh"))
        if row is None or row.client_id != client.client_id:
            return _token_error("invalid_grant", "Nieznany token odświeżania.")
        if row.revoked:
            # Ponowne uzycie zuzytego tokenu: ktos go mogl przechwycic, odcinamy cala zgode.
            revoke_grant(db, row.grant_id)
            return _token_error("invalid_grant", "Token odświeżania był już użyty. Połącz konektor ponownie.")
        if row.expires_at < now():
            return _token_error("invalid_grant", "Token odświeżania wygasł.")
        row.revoked = True
        db.commit()
        return JSONResponse(issue_tokens(db, client, row.scope_list, grant_id=row.grant_id,
                                         organisation_id=row.organisation_id),
                            headers={"Cache-Control": "no-store"})

    return _token_error("unsupported_grant_type")


@router.post("/oauth/revoke")
async def revoke(token: str = Form(""), db: Session = Depends(get_db)):
    row = db.scalar(select(ApiToken).where(ApiToken.token_hash == sha(token)))
    if row is not None and row.kind != "key":
        revoke_grant(db, row.grant_id)
    return JSONResponse({}, status_code=200)
