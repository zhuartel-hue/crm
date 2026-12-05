#!/usr/bin/env python3
"""Buduje statyczna strone sygnavo.com do katalogu public/.

Strony glowna i cennik sa w src/*.html (sam srodek strony), dokumenty prawne
w prawne/*.md (Markdown, zamieniany przez pandoc). Uruchom: python3 build.py
"""
import html
import os
import json
import pathlib
import re
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent / "src"))
from podstrony import PODSTRONY  # noqa: E402

ROOT = pathlib.Path(__file__).parent
OUT = ROOT / "public"

APP = "https://app.sygnavo.com"
LOGIN = APP + "/login"
# Samodzielnej rejestracji jeszcze nie ma: do tego czasu przycisk otwiera e-mail.
TRIAL = "https://app.sygnavo.com/rejestracja"
SITE = "https://sygnavo.com"

# Piksel Meta (Facebook/Instagram). Pusty = strona nie laduje niczego od Meta i nie pokazuje banera cookies.
# Piksel laduje sie dopiero po zgodzie odwiedzajacego (RODO/ePrivacy). Zgoda pamietana w localStorage.
META_PIXEL_ID = os.environ.get("SYGNAVO_META_PIXEL_ID", "").strip()  # test: zmienna srodowiskowa

FIRMA = ("ARI ERDMANN WORLDS sp. z o.o. · ul. Prochowa 5, 89-600 Chojnice · "
         "NIP 5552144076 · KRS 0001179031 · e-mail: info&#64;sygnavo&#46;com")
# Adres e-mail musi byc widoczny (art. 5 ust. 2 pkt 1 ustawy o swiadczeniu uslug droga elektroniczna), ale bez
# linku mailto i z encjami HTML, zeby trudniej go bylo zebrac automatom. Glowna droga kontaktu: formularz /kontakt.

LAYOUT = """<!doctype html>
<html lang="pl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>{title}</title>
<meta name="description" content="{desc}">
{robots}<link rel="canonical" href="{SITE}/{path}">
<meta property="og:title" content="{title}">
<meta property="og:description" content="{desc}">
<meta property="og:image" content="{SITE}/img/og-sygnavo-2.jpg?v=2">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:image:alt" content="Sygnavo. Cała firma w jednym miejscu.">
<meta property="og:locale" content="pl_PL">
<meta property="og:type" content="website">
<meta property="og:site_name" content="Sygnavo">
<meta property="og:url" content="{SITE}/{path}">
<meta name="twitter:card" content="summary_large_image">
<meta name="theme-color" content="#0b0d12">
<link rel="icon" href="/favicon.ico" sizes="any">
<link rel="icon" type="image/svg+xml" href="/img/sygnavo-znak.svg">
<link rel="apple-touch-icon" href="/img/apple-touch-icon.png">
<link rel="stylesheet" href="/styl.css?v={ver}">
{ld}
</head>
<body>
<header class="top" id="top">
 <div class="wrap">
  <a class="logo" href="/"><img src="/img/sygnavo-znak.svg" width="28" height="28" alt="">Sygnavo</a>
  <nav>
   <a href="/#funkcje">Funkcje</a>
   <a href="/#cennik">Cennik</a>
   <a href="/blog">Blog</a>
   <a href="/pomoc">Pomoc</a>
   <a href="{LOGIN}">Zaloguj się</a>
  </nav>
  <div class="act">
   <a class="btn sm login" href="{LOGIN}">Zaloguj</a>
   <a class="btn sm ink" href="{TRIAL}">Wypróbuj za darmo</a>
   <button class="btn menu-btn" aria-label="Menu" onclick="document.getElementById('top').classList.toggle('open')">
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M4 7h16M4 12h16M4 17h16"/></svg>
   </button>
  </div>
 </div>
</header>
{body}
<footer>
 <div class="wrap cols">
  <div>
   <a class="logo" href="/"><img src="/img/sygnavo-znak.svg" width="28" height="28" alt="">Sygnavo</a>
   <p>Cała firma w jednym miejscu.</p>
   <p style="margin-top:10px">{FIRMA}</p>
  </div>
  <div>
   <h4>Program</h4>
   <a href="/#funkcje">Funkcje</a>
   <a href="/cennik">Cennik</a>
   <a href="/pomoc">Centrum pomocy</a>
   <a href="/narzedzia/kalkulator-vat">Kalkulator VAT</a>
   <a href="/blog">Blog</a>
   <a href="/porownanie/firmao">Sygnavo czy Firmao</a>
   <a href="/porownanie/fakturownia">Sygnavo czy Fakturownia</a>
   <a href="/o-nas">O nas</a>
   <a href="/kontakt">Kontakt</a>
   <a href="{LOGIN}">Zaloguj się</a>
  </div>
  <div>
   <h4>Funkcje</h4>
{FUNKCJE}
  </div>
  <div>
   <h4>Integracje</h4>
{INTEGRACJE}
   <h4 style="margin-top:18px">Branże</h4>
{BRANZE}
  </div>
  <div>
   <h4>Dokumenty</h4>
   <a href="/regulamin">Regulamin</a>
   <a href="/polityka-prywatnosci">Polityka prywatności</a>
   <a href="/umowa-powierzenia">Umowa powierzenia (RODO)</a>
   <a href="/regulamin-platnosci">Regulamin płatności</a>
   <a href="/wsparcie-sla">Wsparcie i SLA</a>
   <a href="/prace-na-zamowienie">Prace na zamówienie</a>
   <a href="/cookies">Polityka cookies</a>
{COOKIES_LINK}  </div>
 </div>
</footer>
{PIXEL}<script>document.querySelectorAll('.top nav a').forEach(a=>a.addEventListener('click',()=>document.getElementById('top').classList.remove('open')))</script>
</body>
</html>
"""


ZROBIONE = []  # adresy stron do mapy strony (sitemap.xml)


PIXEL_HTML = """<div id="zgoda" role="dialog" aria-label="Zgoda na cookies" hidden style="position:fixed;left:12px;right:12px;bottom:12px;z-index:50;max-width:560px;margin:0 auto;background:#fff;color:#111;border:1px solid #d6dbe1;border-radius:10px;padding:12px 14px;box-shadow:0 6px 24px rgba(0,0,0,.15);font-size:14px;line-height:1.45">
 Za Twoją zgodą używamy cookies marketingowych Meta (Facebook, Instagram), żeby mierzyć skuteczność naszych reklam i pokazywać je osobom, które odwiedziły stronę. Bez zgody strona działa tak samo. Zgodę zmienisz w każdej chwili w stopce („Ustawienia cookies”). <a href="/cookies">Polityka cookies</a>
 <div style="display:flex;gap:8px;margin-top:10px;flex-wrap:wrap"><button class="btn sm" data-z="1">Zgadzam się</button><button class="btn sm" data-z="0">Nie zgadzam się</button></div>
</div>
<script>(function(){var ID="__ID__",K="sygnavo-zgoda",ROK=365*864e5,b=document.getElementById("zgoda");
function px(){if(window.fbq)return;!function(f,b,e,v,n,t,s){if(f.fbq)return;n=f.fbq=function(){n.callMethod?n.callMethod.apply(n,arguments):n.queue.push(arguments)};if(!f._fbq)f._fbq=n;n.push=n;n.loaded=!0;n.version="2.0";n.queue=[];t=b.createElement(e);t.async=!0;t.src=v;s=b.getElementsByTagName(e)[0];s.parentNode.insertBefore(t,s)}(window,document,"script","https://connect.facebook.net/en_US/fbevents.js");fbq("init",ID);fbq("track","PageView");}
function czytaj(){try{var z=JSON.parse(localStorage.getItem(K));if(z&&(z.m===0||z.m===1)&&Date.now()-z.t<ROK)return z.m;localStorage.removeItem(K)}catch(e){}return null}
function usunMeta(){["_fbp","_fbc"].forEach(function(n){[location.hostname,"."+location.hostname.replace(/^www[.]/,"")].forEach(function(d){document.cookie=n+"=; Max-Age=0; path=/; domain="+d});document.cookie=n+"=; Max-Age=0; path=/"})}
var z=czytaj();if(z===1)px();else if(z===null)b.hidden=false;
b.addEventListener("click",function(e){var v=e.target.getAttribute("data-z");if(v===null)return;v=+v;var bylo=czytaj();
try{localStorage.setItem(K,JSON.stringify({m:v,t:Date.now(),w:1}))}catch(e){}b.hidden=true;
if(v===1)px();else{usunMeta();if(window.fbq||bylo===1)location.reload()}});
document.addEventListener("click",function(e){var a=e.target.closest&&e.target.closest("a");if(!a||!window.fbq)return;var h=a.getAttribute("href")||"";
if(h.indexOf("/rejestracja")>=0)fbq("track","Lead");else if(h.indexOf("/login")>=0)fbq("trackCustom","Logowanie");});
window.sygnavoZgoda=function(){b.hidden=false;b.querySelector("button").focus()};})();</script>
"""


def pixel_html() -> str:
    return PIXEL_HTML.replace("__ID__", META_PIXEL_ID) if META_PIXEL_ID.isdigit() else ""


def ld_json(*objs):
    return "".join('<script type="application/ld+json">' + json.dumps(o, ensure_ascii=False) + "</script>\n"
                   for o in objs)


def faq_ld(pytania):
    return {"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
        {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in pytania]}


ORG_LD = {"@context": "https://schema.org", "@type": "Organization", "name": "Sygnavo", "url": SITE,
          "logo": SITE + "/img/icon-512.png",
          "legalName": "ARI ERDMANN WORLDS sp. z o.o.", "taxID": "5552144076",
          "address": {"@type": "PostalAddress", "streetAddress": "ul. Prochowa 5", "postalCode": "89-600",
                      "addressLocality": "Chojnice", "addressCountry": "PL"}}
APP_LD = {"@context": "https://schema.org", "@type": "SoftwareApplication", "name": "Sygnavo",
          "applicationCategory": "BusinessApplication", "operatingSystem": "Web",
          "url": SITE, "inLanguage": "pl",
          "description": "Faktury z KSeF, klienci, oferty, magazyn i sklep internetowy w jednym programie.",
          "offers": [{"@type": "Offer", "name": n, "price": c, "priceCurrency": "PLN"} for n, c in
                     [("Start", "0"), ("Faktury", "24"), ("Firma", "89"), ("Handel", "139"), ("Biznes", "199")]]}


def page(path, title, desc, body, index=True, ld=""):
    ver = "10"
    robots = "" if index else '<meta name="robots" content="noindex">\n'
    if index:
        ZROBIONE.append(path)
    def kol(*grupy):
        return "\n".join(f'   <a href="/{p["slug"]}">{p["menu"]}</a>' for p in PODSTRONY if p["grupa"] in grupy)
    out = LAYOUT
    for k, v in dict(title=html.escape(title), desc=html.escape(desc), robots=robots,
                     path=path, body=body, ver=ver, SITE=SITE, LOGIN=LOGIN,
                     TRIAL=html.escape(TRIAL), FIRMA=FIRMA, ld=ld, FUNKCJE=kol("funkcje", "przejscie"),
                     INTEGRACJE=kol("integracje"), BRANZE=kol("branze"), PIXEL=pixel_html(),
                     COOKIES_LINK=('   <a href="#" onclick="sygnavoZgoda();return false">Ustawienia cookies</a>\n'
                                   if pixel_html() else "")).items():
        out = out.replace("{" + k + "}", v)
    target = OUT / (path or "index.html")
    target.parent.mkdir(parents=True, exist_ok=True)
    if path and not path.endswith(".html"):
        target = OUT / (path + ".html")
    target.write_text(out, encoding="utf-8")
    print("zapisano", target.relative_to(ROOT))


def fill(text):
    plany = (ROOT / "src" / "_plany.html").read_text(encoding="utf-8")
    text = text.replace("{PLANY}", plany)
    return (text.replace("{TRIAL}", html.escape(TRIAL)).replace("{LOGIN}", LOGIN)
            .replace("{APP}", APP))


# Dokumenty obowiazujace (bez banera „Projekt”, indeksowane, z PDF do pobrania). Pozostale to projekty.
OBOWIAZUJE = {"regulamin": "/dokumenty/sygnavo-regulamin.pdf",
              "polityka-prywatnosci": "/dokumenty/sygnavo-polityka-prywatnosci.pdf",
              "cookies": "/dokumenty/sygnavo-polityka-cookies.pdf"}

PRAWNE = [("01-regulamin.md", "regulamin"), ("02-polityka-prywatnosci.md", "polityka-prywatnosci"),
          ("03-polityka-cookies.md", "cookies"), ("04-umowa-powierzenia.md", "umowa-powierzenia"),
          ("06-regulamin-platnosci.md", "regulamin-platnosci"), ("07-wsparcie-sla.md", "wsparcie-sla"),
          ("09-prace-na-zamowienie.md", "prace-na-zamowienie")]


def legal(md_name, path):
    src = (ROOT / "prawne" / md_name).read_text(encoding="utf-8")
    meta = dict(re.findall(r'^(title|subtitle): "(.*)"$', src, re.M))
    body_md = re.sub(r"^---\n.*?\n---\n", "", src, flags=re.S)
    body_md = re.sub(r"^\s*> \*\*PROJEKT\.\*\*.*?\n\n", "", body_md, count=1, flags=re.S)
    frag = subprocess.run(["pandoc", "-f", "markdown", "-t", "html5", "--shift-heading-level-by=1"],
                          input=body_md, capture_output=True, text=True, check=True).stdout
    frag = re.sub(r"<table", '<div class="tbl"><table', frag)
    frag = frag.replace("</table>", "</table></div>")
    heads = re.findall(r'<h2 id="([^"]+)">(.*?)</h2>', frag, re.S)
    toc = "".join(f'<a href="#{i}">{" ".join(t.split())}</a>' for i, t in heads)
    pdf = OBOWIAZUJE.get(path)
    if pdf:
        naglowek = f'<p><a class="btn sm ghost-d" href="{pdf}" download>Pobierz PDF</a></p>'
    else:
        naglowek = ('<div class="draft"><b>Projekt.</b> Ten dokument czeka na sprawdzenie przez prawnika i jeszcze '
                    'nie obowiązuje. Treść może się zmienić przed startem sprzedaży.</div>')
    body = f"""<article class="doc">
 <div class="eyebrow">Dokument</div>
 <h1>{meta['title']}</h1>
 <p class="sub">{meta.get('subtitle', '')}</p>
 {naglowek}
 <nav class="toc">{toc}</nav>
 {frag}
</article>"""
    opis = {"regulamin": "Regulamin usługi Sygnavo: zasady korzystania z programu, zawarcia i rozwiązania umowy, "
                         "płatności, reklamacje i odpowiedzialność. Usługodawca ARI ERDMANN WORLDS sp. z o.o.",
            "polityka-prywatnosci": "Polityka prywatności Sygnavo: kto przetwarza dane, w jakim celu, jak długo, "
                                    "komu je przekazujemy i jakie masz prawa.",
            "cookies": "Polityka cookies Sygnavo: jakie pliki cookies zapisuje strona i program, po co, "
                       "jak długo i jak zmienić lub wycofać zgodę (Meta Pixel tylko po zgodzie)."}.get(path, meta["title"])
    page(path, meta["title"] + " · Sygnavo", opis, body, index=bool(pdf))


def podstrona(p):
    sekcje = []
    for i, (h, txt, punkty) in enumerate(p["sekcje"]):
        lista = "".join(f"<li>{x}</li>" for x in punkty)
        lista = f"<ul>{lista}</ul>" if lista else ""
        tint = ' class="tint-blue"' if i % 2 else ""
        sekcje.append(f'<section{tint}><div class="wrap"><div class="head txt"><h2>{h}</h2><p>{txt}</p>{lista}'
                      f'</div></div></section>')
    faq = "".join(f"<details><summary>{q}</summary><p>{a}</p></details>" for q, a in p["pytania"])
    inne = "".join(f'<a class="btn ghost-d" href="/{x["slug"]}">{x["menu"]}</a>' for x in PODSTRONY
                    if x is not p and x["grupa"] == p["grupa"])
    if not inne:
        inne = "".join(f'<a class="btn ghost-d" href="/{x["slug"]}">{x["menu"]}</a>' for x in PODSTRONY
                       if x["grupa"] == "funkcje")
    body = f"""<main class="sub {p['kolor']}">
<section class="sub-hero"><div class="wrap"><div class="head">
 <div class="eyebrow">{p['eyebrow']}</div>
 <h1>{p['h1']}</h1>
 <p>{p['lead']}</p>
 <div class="cta"><a class="btn lime" href="{{TRIAL}}">Wypróbuj za darmo</a><a class="btn ghost" href="/cennik">Zobacz cennik</a></div>
</div></div></section>
{''.join(sekcje)}
<section class="tint-pink"><div class="wrap"><div class="head"><h2>Częste pytania</h2></div><div class="faq">{faq}</div></div></section>
<section><div class="wrap"><div class="head"><h2>Zobacz też</h2></div><div class="more">{inne}</div>
<div class="final" style="margin-top:32px"><h2>Cała firma w jednym miejscu</h2><p>Zacznij za 0 zł. 14 dni wybranego planu, bez karty.</p><a class="btn" href="{{TRIAL}}">Wypróbuj za darmo</a></div></div></section>
</main>"""
    crumbs = {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": 1, "name": "Sygnavo", "item": SITE + "/"},
        {"@type": "ListItem", "position": 2, "name": p["menu"], "item": f"{SITE}/{p['slug']}"}]}
    page(p["slug"], p["title"], p["desc"], fill(body), ld=ld_json(faq_ld(p["pytania"]), crumbs))


WIEDZA = ROOT.parent / "docs" / "wiedza"
# allegro: publikowane, gdy wspolna aplikacja Sygnavo na Allegro przejdzie weryfikacje (wlasciciel 5.12.2026:
# przygotowania tak; aplikacje zaklada po 17.12 na koncie firmowym ARI). Do tego czasu instrukcja tylko w programie.
# przeniesienie-z-*: do czasu wdrozenia przeniesienia danych na produkcje (5.12.2026, galaz h0r2hk)
POMOC_POMIN = {"allegro", "strona-sygnavo-com", "claude-wysyla-maile", "dlaczego-stare-polaczenia-bez-numerow",
               "przeniesienie-z-ifirma", "przeniesienie-z-firmao", "import-danych"}


def _md_strony(katalog):
    out = []
    for f in sorted((WIEDZA / katalog).glob("*.md")):
        txt = f.read_text(encoding="utf-8")
        if f.stem in POMOC_POMIN or "Dla klientów: nie" in "\n".join(txt.splitlines()[:4]):
            continue
        tytul = txt.splitlines()[0].lstrip("# ").strip()
        out.append((f.stem, tytul, txt))
    return out


def _pomoc_html(txt, katalog):
    linie = txt.splitlines()[1:]
    data = ""
    while linie and (not linie[0].strip() or "Aktualizacja" in linie[0] or linie[0].startswith("Moduł:")):
        m = re.search(r"Aktualizacja: (\d{4}-\d\d-\d\d)", linie[0])
        data = data or (m.group(1) if m else "")
        linie = linie[1:]
    frag = subprocess.run(["pandoc", "-f", "markdown", "-t", "html5", "--shift-heading-level-by=0"],
                          input="\n".join(linie), capture_output=True, text=True, check=True).stdout
    frag = re.sub(r'src="(?:\.\./zrzuty|img)/([\w-]+)\.png"', r'src="/pomoc/img/\1.webp" loading="lazy"', frag)
    frag = re.sub(r'href="(?:\.\./moduly/)?([\w-]+)\.md(#[\w-]+)?"', r'href="/pomoc/\1\2"', frag)
    frag = re.sub(r'href="\.\./faq/([\w-]+)\.md"', r'href="/pomoc/pytania/\1"', frag)
    frag = re.sub(r"<table", '<div class="tbl"><table', frag).replace("</table>", "</table></div>")
    frag = re.sub(r"<figcaption.*?</figcaption>", "", frag)
    return frag, data


def pomoc():
    (OUT / "pomoc" / "img").mkdir(parents=True, exist_ok=True)
    for png in list((WIEDZA / "zrzuty").glob("*.png")) + list((WIEDZA / "moduly" / "img").glob("*.png")):
        cel = OUT / "pomoc" / "img" / (png.stem + ".webp")
        if not cel.exists() or cel.stat().st_mtime < png.stat().st_mtime:
            subprocess.run(["convert", str(png), "-resize", "1400x>", "-quality", "82", str(cel)], check=True)
    moduly, faq = _md_strony("moduly"), _md_strony("faq")
    znane = {s for s, _, _ in moduly}
    for katalog, lista, prefix in (("moduly", moduly, "pomoc/"), ("faq", faq, "pomoc/pytania/")):
        for slug, tytul, txt in lista:
            frag, data = _pomoc_html(txt, katalog)
            # linki do instrukcji, ktorych nie publikujemy, zamieniamy na zwykly tekst
            frag = re.sub(r'<a href="/pomoc/([\w-]+)">(.*?)</a>',
                          lambda m: m.group(0) if m.group(1) in znane else m.group(2), frag)
            akapity = [re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", a)).strip() for a in re.findall(r"<p>(.*?)</p>", frag, re.S)]
            opis = next((a for a in akapity if len(a) > 40), tytul)
            if len(opis) > 155:
                opis = opis[:152].rsplit(" ", 1)[0] + "…"
            body = f"""<article class="doc pomoc">
 <div class="eyebrow"><a href="/pomoc">Centrum pomocy</a></div>
 <h1>{html.escape(tytul)}</h1>
 <p class="sub">{'Aktualizacja: ' + data if data else ''}</p>
 {frag}
 <div class="final" style="margin-top:40px"><h2>Nie znalazłeś odpowiedzi?</h2><p>Napisz do nas, odpowiadamy w dni robocze.</p><a class="btn" href="/kontakt">Napisz do nas</a></div>
</article>"""
            crumbs = {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": "Centrum pomocy", "item": SITE + "/pomoc"},
                {"@type": "ListItem", "position": 2, "name": tytul, "item": f"{SITE}/{prefix}{slug}"}]}
            page(prefix + slug, tytul + " · Sygnavo" if len(tytul) < 55 else tytul, opis, body, ld=ld_json(crumbs))
    karty = "".join(f'<a class="f" href="/pomoc/{s}"><h3>{html.escape(t)}</h3></a>' for s, t, _ in moduly)
    pyt = "".join(f'<li><a href="/pomoc/pytania/{s}">{html.escape(t)}</a></li>' for s, t, _ in faq)
    body = f"""<main class="sub k1">
<section class="sub-hero"><div class="wrap"><div class="head">
 <div class="eyebrow">Centrum pomocy</div><h1>Jak to zrobić w Sygnavo?</h1>
 <p>Instrukcje krok po kroku, ze zrzutami ekranu. Te same odpowiedzi zna asystent w okienku Pomoc w programie.</p>
</div></div></section>
<section><div class="wrap"><div class="head"><h2>Instrukcje</h2></div><div class="grid pomoc-grid">{karty}</div></div></section>
<section class="tint-blue"><div class="wrap"><div class="head"><h2>Częste pytania</h2></div><ul class="pyt">{pyt}</ul></div></section>
</main>"""
    page("pomoc", "Centrum pomocy: instrukcje programu · Sygnavo", "Instrukcje Sygnavo krok po kroku: faktury, KSeF, koszty, kontrahenci, "
         "magazyn, zamówienia, raporty i ustawienia.", body)


HUBY = {
    "integracje": ("Integracje", "Sygnavo łączy się z tym, czego już używasz",
                   "KSeF, GUS, biała lista VAT, Shopify, Allegro, kurierzy i poczta. Każda integracja działa w tle, "
                   "a dane trafiają tam, gdzie ich szukasz.",
                   "Integracje Sygnavo: KSeF, GUS, biała lista VAT, Shopify, Allegro, Apaczka, poczta Gmail i IMAP."),
    "branze": ("Branże", "Sygnavo dla Twojej branży",
               "Jeden program, ustawiony pod to, jak pracujesz: komis, sklep internetowy, hurtownia albo usługi.",
               "Sygnavo dla autokomisu, sklepu internetowego, hurtowni i firmy usługowej."),
}


TYTULY_HUBOW = {"integracje": "Integracje: KSeF, GUS, Shopify, Allegro, kurierzy · Sygnavo",
                "branze": "Program do faktur i CRM dla Twojej branży · Sygnavo"}


def huby():
    for grupa, (eyebrow, h1, lead, desc) in HUBY.items():
        karty = "".join(f'<a class="f {p["kolor"]}" href="/{p["slug"]}"><h3>{p["menu"]}</h3><p>{p["lead"]}</p></a>'
                        for p in PODSTRONY if p["grupa"] == grupa)
        body = f"""<main class="sub k1">
<section class="sub-hero"><div class="wrap"><div class="head"><div class="eyebrow">{eyebrow}</div><h1>{h1}</h1><p>{lead}</p></div></div></section>
<section><div class="wrap"><div class="grid pomoc-grid">{karty}</div></div></section>
</main>"""
        page(grupa, TYTULY_HUBOW[grupa], desc, body)


def blog():
    wpisy = []
    for f in sorted((ROOT / "blog").glob("*.md")):
        src = f.read_text(encoding="utf-8")
        meta = dict(re.findall(r'^(title|desc|date): "(.*)"$', src, re.M))
        md = re.sub(r"^---\n.*?\n---\n", "", src, flags=re.S)
        frag = subprocess.run(["pandoc", "-f", "markdown", "-t", "html5"], input=md, capture_output=True,
                              text=True, check=True).stdout
        frag = re.sub(r"<table", '<div class="tbl"><table', frag).replace("</table>", "</table></div>")
        wpisy.append((f.stem, meta))
        body = f"""<article class="doc pomoc">
 <div class="eyebrow"><a href="/blog">Blog</a> · {meta['date']}</div>
 <h1>{html.escape(meta['title'])}</h1>
 {frag}
 <div class="final" style="margin-top:40px"><h2>Cała firma w jednym miejscu</h2><p>Faktury z KSeF, koszty, klienci i magazyn. Start za 0 zł.</p><a class="btn" href="{{TRIAL}}">Wypróbuj za darmo</a></div>
</article>"""
        art = {"@context": "https://schema.org", "@type": "Article", "headline": meta["title"],
               "description": meta["desc"], "datePublished": meta["date"], "inLanguage": "pl",
               "author": {"@type": "Organization", "name": "Sygnavo"},
               "publisher": {"@type": "Organization", "name": "Sygnavo", "logo": SITE + "/img/icon-512.png"},
               "mainEntityOfPage": f"{SITE}/blog/{f.stem}"}
        page("blog/" + f.stem, meta["title"] + " · Sygnavo" if len(meta["title"]) < 55 else meta["title"], meta["desc"], fill(body), ld=ld_json(art))
    wpisy.sort(key=lambda w: w[1]["date"], reverse=True)
    karty = "".join(f'<a class="f" href="/blog/{s}"><small class="eyebrow">{m["date"]}</small><h3>{html.escape(m["title"])}</h3>'
                    f'<p>{html.escape(m["desc"])}</p></a>' for s, m in wpisy)
    body = f"""<main class="sub k3">
<section class="sub-hero"><div class="wrap"><div class="head"><div class="eyebrow">Blog</div><h1>Poradniki dla małej firmy</h1>
<p>KSeF, faktury, VAT, magazyn i porządek w firmie. Krótko i konkretnie.</p></div></div></section>
<section><div class="wrap"><div class="grid pomoc-grid blog-grid">{karty}</div></div></section>
</main>"""
    page("blog", "Blog: poradniki o fakturach i VAT dla małej firmy · Sygnavo", "Poradniki Sygnavo: KSeF, faktury, VAT, biała lista, magazyn i porządek w małej firmie.", body)


def mapa():
    adresy = "".join(f"<url><loc>{SITE}/{a}</loc></url>" for a in ZROBIONE)
    (OUT / "sitemap.xml").write_text('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/'
                                    f'schemas/sitemap/0.9">{adresy}</urlset>\n', encoding="utf-8")
    (OUT / "robots.txt").write_text(f"User-agent: *\nAllow: /\n\nSitemap: {SITE}/sitemap.xml\n", encoding="utf-8")
    print("zapisano sitemap.xml i robots.txt,", len(ZROBIONE), "adresow")


FAQ_GLOWNA = re.findall(r"<details><summary>(.*?)</summary><p>(.*?)</p></details>",
                        (ROOT / "src" / "index.html").read_text(encoding="utf-8"))


def techniczne():
    """Dokumentacja techniczna dla partnerow (np. weryfikacja aplikacji Sygnavo w Allegro REST API)."""
    for f in sorted((ROOT / "techniczne").glob("*.md")):
        src = f.read_text(encoding="utf-8")
        meta = dict(re.findall(r'^(title|subtitle): "(.*)"$', src, re.M))
        body_md = re.sub(r"^---\n.*?\n---\n", "", src, flags=re.S)
        frag = subprocess.run(["pandoc", "-f", "markdown", "-t", "html5", "--shift-heading-level-by=1"],
                              input=body_md, capture_output=True, text=True, check=True).stdout
        frag = re.sub(r"<table", '<div class="tbl"><table', frag).replace("</table>", "</table></div>")
        heads = re.findall(r'<h2 id="([^"]+)">(.*?)</h2>', frag, re.S)
        toc = "".join(f'<a href="#{i}">{" ".join(t.split())}</a>' for i, t in heads)
        body = f"""<article class="doc">
 <div class="eyebrow">Dokumentacja techniczna</div>
 <h1>{meta['title']}</h1>
 <p class="sub">{meta.get('subtitle', '')}</p>
 <nav class="toc">{toc}</nav>
 {frag}
</article>"""
        page(f.stem, meta["title"] + " · Sygnavo", meta.get("subtitle", meta["title"]), body)


def main():
    page("", "Sygnavo · Prosty program do faktur, CRM i magazyn online",
         "Prosty program do faktur, klientów, ofert i magazynu w jednym miejscu. Na komputerze i w telefonie. "
         "Plan Start za 0 zł, pozostałe plany 14 dni za darmo, bez karty.",
         fill((ROOT / "src" / "index.html").read_text(encoding="utf-8")),
         ld=ld_json(ORG_LD, APP_LD, faq_ld(FAQ_GLOWNA)))
    page("cennik", "Cennik programu do faktur i CRM · Sygnavo",
         "Cennik Sygnavo: Start 0 zł, Faktury 24 zł, Firma 89 zł, Handel 139 zł, Biznes 199 zł za osobę miesięcznie.",
         fill((ROOT / "src" / "cennik.html").read_text(encoding="utf-8")))
    for md, adres in PRAWNE:
        legal(md, adres)
    for p in PODSTRONY:
        podstrona(p)
    page("narzedzia/kalkulator-vat", "Kalkulator VAT brutto netto online, także VAT marża · Sygnavo",
         "Darmowy kalkulator VAT: brutto z netto, netto z brutto, VAT w procedurze marży i kwota słownie do faktury.",
         fill((ROOT / "src" / "kalkulator-vat.html").read_text(encoding="utf-8")))
    page("o-nas", "O nas: kto tworzy program Sygnavo · Sygnavo", "Sygnavo powstało jako własny program firmy handlowo-usługowej. Kim jesteśmy, "
         "jak pracujemy i kto jest dostawcą programu.", fill((ROOT / "src" / "o-nas.html").read_text(encoding="utf-8")))
    page("kontakt", "Kontakt: pytania o program i wdrożenie · Sygnavo", "Kontakt z Sygnavo: pytania o program, wdrożenie, przeniesienie danych "
         "i funkcje na zamówienie. Dane firmy ARI ERDMANN WORLDS sp. z o.o.",
         fill((ROOT / "src" / "kontakt.html").read_text(encoding="utf-8")))
    page("porownanie/firmao", "Sygnavo czy Firmao? Porównanie cen i funkcji",
         "Sygnavo i Firmao: darmowy plan, okres próbny, ceny za osobę, KSeF, magazyn i konto dla księgowej. "
         "Porównanie na podstawie cennika, ze źródłem.", fill((ROOT / "src" / "porownanie" / "firmao.html").read_text(encoding="utf-8")))
    page("porownanie/fakturownia", "Sygnavo czy Fakturownia? Porównanie planów",
         "Sygnavo i Fakturownia: darmowy plan, KSeF, magazyn, CRM, oferty i zamówienia. Porównanie na podstawie "
         "cennika, ze źródłem.", fill((ROOT / "src" / "porownanie" / "fakturownia.html").read_text(encoding="utf-8")))
    techniczne()
    huby()
    blog()
    pomoc()
    mapa()


if __name__ == "__main__":
    main()
