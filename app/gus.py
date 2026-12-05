"""Dane firmy po NIP z rejestru REGON (GUS, usluga BIR 1.1, SOAP).

Darmowe. Produkcja wymaga klucza uzytkownika od GUS (zmienna GUS_API_KEY, wniosek: regon_bir@stat.gov.pl).
Bez klucza: na panelu testowym uzywamy srodowiska testowego GUS z publicznym kluczem testowym,
na produkcji GUS jest pomijany (zostaje sama biala lista VAT).

Sesja GUS (sid) zyje 60 minut; trzymamy ja w pamieci procesu tylko jako przyspieszenie (zgubienie
nie szkodzi, logujemy sie ponownie).
"""
from __future__ import annotations

import html
import os
import re
import time
import xml.etree.ElementTree as ET

import httpx

from . import config

URLS = {
    "prod": "https://wyszukiwarkaregon.stat.gov.pl/wsBIR/UslugaBIRzewnPubl.svc",
    "test": "https://wyszukiwarkaregontest.stat.gov.pl/wsBIR/UslugaBIRzewnPubl.svc",
}
TEST_KEY = "abcde12345abcde12345"  # publiczny klucz srodowiska testowego GUS
NS = "http://CIS/BIR/PUBL/2014/07"
ACTION = NS + "/IUslugaBIRzewnPubl/"
SESSION_SECONDS = 50 * 60

_session: dict[str, tuple[float, str]] = {}


class GusError(RuntimeError):
    pass


def settings() -> tuple[str, str] | None:
    """(adres uslugi, klucz) albo None, gdy GUS nie jest skonfigurowany."""
    key = os.environ.get("GUS_API_KEY", "").strip()
    env = os.environ.get("GUS_ENV", "").strip().lower()
    if key:
        return URLS["test" if env == "test" else "prod"], key
    if config.TEST_PANEL or env == "test":
        return URLS["test"], TEST_KEY
    return None


# Do testow mozna podmienic: http_post(url, body, headers) -> httpx.Response
def http_post(url: str, body: str, headers: dict) -> httpx.Response:
    from . import net
    return net.send("POST", lambda: httpx.post(url, content=body.encode("utf-8"), headers=headers, timeout=10.0),
                    retries=2)  # zapytanie z formularza: krotko


def _envelope(url: str, action: str, body: str) -> str:
    return (
        '<soap:Envelope xmlns:soap="http://www.w3.org/2003/05/soap-envelope" '
        f'xmlns:ns="{NS}" xmlns:dat="{NS}/DataContract">'
        '<soap:Header xmlns:wsa="http://www.w3.org/2005/08/addressing">'
        f"<wsa:To>{url}</wsa:To><wsa:Action>{ACTION}{action}</wsa:Action></soap:Header>"
        f"<soap:Body>{body}</soap:Body></soap:Envelope>"
    )


def _call(url: str, action: str, body: str, sid: str = "") -> str:
    headers = {"Content-Type": "application/soap+xml; charset=utf-8"}
    if sid:
        headers["sid"] = sid
    try:
        r = http_post(url, _envelope(url, action, body), headers)
    except httpx.HTTPError as e:
        raise GusError(f"Brak połączenia z GUS: {e}") from None
    if r.status_code >= 400:
        raise GusError(f"GUS odpowiedział błędem {r.status_code}")
    m = re.search(rf"<{action}Result>(.*?)</{action}Result>", r.text, re.S)
    if not m:
        return ""
    return html.unescape(m.group(1)).strip()


def _sid(url: str, key: str, fresh: bool = False) -> str:
    hit = _session.get(url)
    if hit and not fresh and time.monotonic() - hit[0] < SESSION_SECONDS:
        return hit[1]
    sid = _call(url, "Zaloguj", f"<ns:Zaloguj><ns:pKluczUzytkownika>{html.escape(key)}</ns:pKluczUzytkownika></ns:Zaloguj>")
    if not sid:
        raise GusError("GUS odrzucił klucz użytkownika.")
    _session[url] = (time.monotonic(), sid)
    return sid


def _rows(xml_text: str) -> list[dict]:
    if not xml_text:
        return []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return []
    return [{(el.tag or ""): (el.text or "").strip() for el in dane} for dane in root.findall("dane")]


def _street(row: dict) -> str:
    """"ul. Prochowa" + "5" + "2" -> "ul. Prochowa 5/2"; bez ulicy (wies): miejscowosc + numer."""
    base = row.get("Ulica") or row.get("Miejscowosc") or ""
    no = row.get("NrNieruchomosci") or ""
    flat = row.get("NrLokalu") or ""
    return " ".join(x for x in (base, no + (f"/{flat}" if flat else "")) if x).strip()


def lookup(nip: str) -> dict | None:
    """Dane z REGON dla NIP (10 cyfr, juz sprawdzony). None, gdy GUS niedostepny albo nie zna NIP-u."""
    cfg = settings()
    if cfg is None:
        return None
    url, key = cfg
    body = f"<ns:DaneSzukajPodmioty><ns:pParametryWyszukiwania><dat:Nip>{nip}</dat:Nip></ns:pParametryWyszukiwania></ns:DaneSzukajPodmioty>"
    rows = _rows(_call(url, "DaneSzukajPodmioty", body, _sid(url, key)))
    if not rows:  # sesja mogla wygasnac po stronie GUS: jedna proba z nowa sesja
        rows = _rows(_call(url, "DaneSzukajPodmioty", body, _sid(url, key, fresh=True)))
    rows = [r for r in rows if r.get("Regon") and not r.get("ErrorCode")]
    if not rows:
        return None
    # Jednostka glowna (P/F) przed lokalnymi (LP/LF), czynna przed zakonczona.
    rows.sort(key=lambda r: (r.get("Typ", "") not in ("P", "F"), bool(r.get("DataZakonczeniaDzialalnosci"))))
    row = rows[0]
    out = dict(
        nip=nip, name=row.get("Nazwa", ""), regon=row.get("Regon", ""), krs="",
        street=_street(row), postal_code=row.get("KodPocztowy", ""),
        city=row.get("MiejscowoscPoczty") or row.get("Miejscowosc", ""),
        typ=row.get("Typ", ""), ended=row.get("DataZakonczeniaDzialalnosci", ""), legal_form="",
    )
    if out["typ"] == "P":  # osoba prawna / spolka: numer KRS i forma prawna z pelnego raportu
        try:
            rep = _rows(_call(url, "DanePobierzPelnyRaport",
                              f"<ns:DanePobierzPelnyRaport><ns:pRegon>{out['regon']}</ns:pRegon>"
                              "<ns:pNazwaRaportu>BIR11OsPrawna</ns:pNazwaRaportu></ns:DanePobierzPelnyRaport>",
                              _sid(url, key)))
        except GusError:
            rep = []
        if rep:
            r = rep[0]
            reg = (r.get("praw_rodzajRejestruEwidencji_Nazwa") or "").upper()
            num = re.sub(r"\D", "", r.get("praw_numerWRejestrzeEwidencji") or "")
            if num and ("KRS" in reg or "PRZEDSIĘBIORC" in reg or "STOWARZYSZ" in reg or not reg):
                out["krs"] = num.zfill(10)
            out["legal_form"] = (r.get("praw_szczegolnaFormaPrawna_Nazwa") or r.get("praw_podstawowaFormaPrawna_Nazwa") or "")
            out["name"] = r.get("praw_nazwa") or out["name"]
    return out
