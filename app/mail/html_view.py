"""Bezpieczne wyswietlanie maili HTML (jak w Gmailu).

Tresc HTML maila jest oczyszczana przed pokazaniem w ramce (iframe z sandbox, bez skryptow):
- usuwamy skrypty, ramki, obiekty, formularze, zewnetrzne arkusze stylow, meta refresh i zdarzenia on*,
- obrazki osadzone (cid:, np. kod QR InPost) wskazuja na zapisany zalacznik,
- obrazy z internetu sa domyslnie ukryte (nadawca nie wie, ze mail otwarto); po "Pokaz obrazy" ida przez
  serwer posredniczacy Sygnavo (/poczta/obraz), wiec nadawca nie widzi adresu IP ani przegladarki,
- piksele sledzace (obrazki 1x1, ukryte) usuwamy zawsze,
- linki otwieraja sie w nowej karcie bez naglowka Referer.
"""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import re
import socket
from html import escape as html_escape
from html.parser import HTMLParser
from urllib.parse import quote, urljoin, urlsplit


from .. import config

DROP_TAGS = {"script", "noscript", "iframe", "frame", "frameset", "object", "embed", "applet", "link", "base",
             "form", "input", "button", "select", "textarea", "video", "audio", "source", "track", "svg", "math",
             "template", "portal", "dialog"}
URL_ATTRS = {"href", "action", "formaction", "xlink:href", "poster", "longdesc", "dynsrc", "lowsrc", "ping"}
SAFE_LINK = re.compile(r"^(https?:|mailto:|tel:|#)", re.I)
CSS_URL = re.compile(r"""url\(\s*(['"]?)(.*?)\1\s*\)""", re.I | re.S)
CSS_IMPORT = re.compile(r"@import[^;]*;?", re.I)
CSS_EXPR = re.compile(r"expression\s*\(|behavior\s*:|-moz-binding", re.I)
TRACKER = re.compile(r"(pixel|beacon|/open[./?]|/track(ing)?/|report-email|/wf/open)", re.I)
PX = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*(px)?\s*$", re.I)

# Dopisywane na koncu <head>: mail zawsze na bialej "kartce" (tez w ciemnym motywie Sygnavo, bo kolory
# nadawcy sa ustawione pod jasne tlo), obrazki i tabele nie wychodza poza szerokosc telefonu.
EXTRA_CSS = (":root{color-scheme:light only!important}"
             "html,body{background-color:#fff;margin:0;padding:0;overflow-wrap:break-word}"
             "body{padding:8px!important;box-sizing:border-box}"
             "img{max-width:100%!important}"  # wysokosc zwezonego obrazka liczy static/mailframe.js (proporcje)
             "table{max-width:100%!important}"
             "pre{white-space:pre-wrap}")

# Wstawiane NA POCZATKU dokumentu, przed trescia maila: domyslny krój pisma i kolor, gdy nadawca ich nie
# ustawil (zwykly mail z Gmaila nie podaje kroju, a przegladarka bierze wtedy szeryfowy Times New Roman,
# Gmail i Firmao pokazuja go bezszeryfowym). Bez !important i z waga 0 (:where): kazdy styl nadawcy (jego
# <style>, style="", <font face>) wygrywa. Celowo bez rozmiaru i interlinii: te dziedzicza tez tabele
# newsletterow, ktore ich nie podaja, a zaprojektowane maile maja wygladac dokladnie jak dotad.
# Kolor ciemny, bo kartka maila jest zawsze biala (tez w ciemnym motywie).
BASE_CSS = (":where(body){font-family:ui-sans-serif,-apple-system,BlinkMacSystemFont,\"Segoe UI\",Roboto,"
            "\"Helvetica Neue\",Arial,sans-serif;color:#1f2328}")

CSP = ("default-src 'none'; img-src 'self' data:; style-src 'unsafe-inline'; font-src data:; "
       "form-action 'none'; frame-ancestors 'self'; base-uri 'none'; "
       "sandbox allow-same-origin allow-popups allow-popups-to-escape-sandbox")


def sign(url: str) -> str:
    return hmac.new(config.SECRET_KEY.encode(), ("obraz|" + url).encode(), hashlib.sha256).hexdigest()[:32]


def proxy_url(url: str) -> str:
    return f"/poczta/obraz?u={quote(url, safe='')}&s={sign(url)}"


def _px(v: str | None) -> float | None:
    m = PX.match(v or "")
    return float(m.group(1)) if m else None


def _style_px(style: str, prop: str) -> float | None:
    m = re.search(r"(?:^|;)\s*" + prop + r"\s*:\s*([^;]+)", style or "", re.I)
    return _px(m.group(1)) if m else None


class Rewriter:
    """Zamienia adresy obrazkow: cid: -> zalacznik Sygnavo, http(s) -> serwer posredniczacy albo nic."""

    def __init__(self, cid_url, show_remote: bool):
        self.cid_url = cid_url  # cid -> adres zalacznika albo None
        self.show = show_remote
        self.remote = 0  # ile obrazow z internetu jest w tresci (do paska "Pokaz obrazy")

    def image(self, src: str) -> str | None:
        s = (src or "").strip()
        low = s.lower()
        if low.startswith("cid:"):
            return self.cid_url(s[4:].strip().strip("<>"))
        if low.startswith("data:image/") and not low.startswith("data:image/svg"):
            return s
        if low.startswith("//"):
            s, low = "https:" + s, "https:" + low
        if low.startswith(("http://", "https://")):
            self.remote += 1
            return proxy_url(s) if self.show else None
        return None

    def css(self, text: str) -> str:
        text = CSS_IMPORT.sub("", text or "")
        text = CSS_EXPR.sub("", text)

        def repl(m):
            new = self.image(m.group(2))
            return f"url('{new}')" if new else "none"
        return CSS_URL.sub(repl, text)


SKIP_CONTENT = {"script", "noscript", "iframe", "frameset", "object", "applet", "svg", "math", "template",
                "textarea", "select", "button", "video", "audio", "portal", "dialog", "title"}
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr", "param"}


def _is_tracker(a: dict, src: str) -> bool:
    style = a.get("style", "")
    w = _px(a.get("width")) if "width" in a else _style_px(style, "width")
    h = _px(a.get("height")) if "height" in a else _style_px(style, "height")
    if (w is not None and w <= 2) or (h is not None and h <= 2):
        return True
    if re.search(r"display\s*:\s*none|visibility\s*:\s*hidden", style, re.I):
        return True
    return bool(TRACKER.search(src)) and (w is None or w <= 3) and (h is None or h <= 3)


class _Sanitizer(HTMLParser):
    """Przepisuje dokument znacznik po znaczniku, bez przebudowy drzewa: uklad maila zostaje taki jak u nadawcy
    (np. przycisk <a> obejmujacy tabele, ktory parser drzewa rozbilby na dwa elementy i link by nie dzialal)."""

    def __init__(self, rw: "Rewriter"):
        super().__init__(convert_charrefs=False)
        self.rw = rw
        self.out: list[str] = []
        self.skip: list[str] = []  # otwarte usuwane elementy (cala zawartosc pomijamy)
        self.in_style = False

    def _tag(self, tag: str, attrs: list, closed: bool) -> None:
        if self.skip:
            if tag == self.skip[-1] and not closed and tag not in VOID:
                self.skip.append(tag)
            return
        if tag in SKIP_CONTENT:
            if not closed and tag not in VOID:
                self.skip.append(tag)
            return
        if tag in DROP_TAGS:
            return  # sam znacznik (link, base, form, input...), zawartosc zostaje
        a: dict[str, str] = {}
        for k, v in attrs:
            k = (k or "").lower()
            if not k or k.startswith("on") or k in ("srcset", "formaction", "ping", "integrity", "nonce", "autofocus"):
                continue
            a[k] = v if v is not None else ""
        if tag == "meta" and a.get("http-equiv", "").lower() in ("refresh", "set-cookie", "content-security-policy"):
            return
        if "style" in a:
            a["style"] = self.rw.css(a["style"])
        if "background" in a:
            new = self.rw.image(a["background"])
            if new:
                a["background"] = new
            else:
                del a["background"]
        if tag == "img":
            src = a.get("src", "")
            if src and not src.lower().lstrip().startswith(("cid:", "data:")) and _is_tracker(a, src):
                return
            new = self.rw.image(src)
            if new:
                a["src"] = new
            else:
                a.pop("src", None)
        for k in list(a):
            if k in URL_ATTRS:
                if k == "href" and tag in ("a", "area") and SAFE_LINK.match(a[k].strip()):
                    continue
                del a[k]
        if tag in ("a", "area") and a.get("href") and not a["href"].startswith("#"):
            a["target"] = "_blank"
            a["rel"] = "noopener noreferrer"
        parts = "".join(f' {k}="{html_escape(v, quote=True)}"' for k, v in a.items())
        self.out.append(f"<{tag}{parts}{' /' if closed else ''}>")
        if tag == "style" and not closed:
            self.in_style = True

    def handle_starttag(self, tag, attrs):
        self._tag(tag, attrs, False)

    def handle_startendtag(self, tag, attrs):
        self._tag(tag, attrs, True)

    def handle_endtag(self, tag):
        if self.skip:
            if tag == self.skip[-1]:
                self.skip.pop()
            return
        if tag in SKIP_CONTENT or tag in DROP_TAGS:
            return
        if tag == "style":
            self.in_style = False
        self.out.append(f"</{tag}>")

    def handle_data(self, data):
        if not self.skip:
            self.out.append(self.rw.css(data) if self.in_style else data)

    def handle_entityref(self, name):
        if not self.skip:
            self.out.append(f"&{name};")

    def handle_charref(self, name):
        if not self.skip:
            self.out.append(f"&#{name};")

    def handle_comment(self, data):
        pass  # komentarze (tez warunkowe dla Outlooka) pomijamy; tresc poza nimi zostaje

    def handle_decl(self, decl):
        pass

    def handle_pi(self, data):
        pass

    def unknown_decl(self, data):
        pass


def render(html: str, cid_url, show_remote: bool) -> tuple[str, int]:
    """(oczyszczony dokument HTML, liczba obrazow z internetu)."""
    rw = Rewriter(cid_url, show_remote)
    if not (html or "").strip():
        return "", 0
    p = _Sanitizer(rw)
    try:
        p.feed(html)
        p.close()
    except Exception:  # noqa: BLE001 - zepsuty HTML: pokazujemy to, co udalo sie przepisac
        pass
    head = ('<!DOCTYPE html><meta charset="utf-8"><meta name="referrer" content="no-referrer">'
            f"<style>{BASE_CSS}</style>")
    # Nasze style na koncu dokumentu, zeby wygrywaly z ustawieniami nadawcy.
    return head + "".join(p.out) + f"<style>{EXTRA_CSS}</style>", rw.remote


def count_remote(html: str) -> int:
    return render(html, lambda cid: None, False)[1]


# --- serwer posredniczacy obrazow

MAX_IMAGE = 5 * 1024 * 1024
IMAGE_TYPES = {"image/png", "image/jpeg", "image/jpg", "image/gif", "image/webp", "image/avif", "image/bmp",
               "image/x-icon", "image/vnd.microsoft.icon"}


class ProxyError(Exception):
    pass


def _public_host(host: str, port: int) -> str:
    """Chroni przed odpytywaniem sieci wewnetrznej serwera (SSRF): wszystkie adresy hosta musza byc publiczne.
    Zwraca sprawdzony adres IP, z ktorym potem laczymy sie bezposrednio (bez ponownego DNS, wiec podmiana
    odpowiedzi DNS miedzy sprawdzeniem a polaczeniem nic nie da)."""
    if not host:
        raise ProxyError("brak hosta")
    try:
        infos = socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)
    except socket.gaierror as e:
        raise ProxyError("nieznany host") from e
    if not infos:
        raise ProxyError("nieznany host")
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if not ip.is_global or ip.is_multicast:
            raise ProxyError("adres niepubliczny")
    return infos[0][4][0]


_transport = None  # tylko testy: podstawiony transport httpx


def fetch_image(url: str) -> tuple[bytes, str]:
    import httpx

    for _ in range(4):
        u = urlsplit(url)
        if u.scheme not in ("http", "https") or not u.hostname:
            raise ProxyError("zly adres")
        default = 443 if u.scheme == "https" else 80
        port = u.port or default
        ip = _public_host(u.hostname, port)
        # Laczymy sie z juz sprawdzonym IP; Host i SNI (certyfikat TLS) zostaja dla prawdziwej nazwy.
        ip_host = f"[{ip}]" if ":" in ip else ip
        target = f"{u.scheme}://{ip_host}:{port}{u.path or '/'}" + (f"?{u.query}" if u.query else "")
        host_hdr = u.hostname if port == default else f"{u.hostname}:{port}"
        ext = {"sni_hostname": u.hostname} if u.scheme == "https" else {}
        with httpx.Client(timeout=8.0, follow_redirects=False, trust_env=False, transport=_transport,
                          headers={"User-Agent": "Mozilla/5.0 (compatible; SygnavoImageProxy/1.0)",
                                   "Accept": "image/avif,image/webp,image/png,image/*;q=0.8"}) as c:
            req = c.build_request("GET", target, headers={"Host": host_hdr}, extensions=ext)
            r = c.send(req, stream=True)
            try:
                if r.status_code in (301, 302, 303, 307, 308) and r.headers.get("location"):
                    url = urljoin(url, r.headers["location"])
                    continue
                if r.status_code != 200:
                    raise ProxyError(f"HTTP {r.status_code}")
                ctype = (r.headers.get("content-type") or "").split(";")[0].strip().lower()
                if ctype not in IMAGE_TYPES:
                    raise ProxyError("to nie obrazek")
                buf = bytearray()
                for chunk in r.iter_bytes():
                    buf += chunk
                    if len(buf) > MAX_IMAGE:
                        raise ProxyError("za duzy")
                return bytes(buf), ctype
            finally:
                r.close()
    raise ProxyError("za duzo przekierowan")
