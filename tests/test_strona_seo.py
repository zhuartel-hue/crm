"""SEO strony sygnavo.com (watek SEO, 5.12.2026): bledy, ktore nie moga wrocic."""
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent
PUBLIC = ROOT / "strona" / "public"


def test_adres_z_ukosnikiem_przekierowuje_zamiast_404():
    # /cennik/ dawalo 404 na produkcji; Caddy ma przekierowac na /cennik.
    blok = (ROOT / "deploy" / "serwer" / "Caddyfile").read_text().split("{$SITE_DOMAIN", 1)[1].split("\n}", 1)[0]
    assert re.search(r"@ukosnik path_regexp ukosnik \^\(/\.\+\)/\$", blok)
    assert "redir @ukosnik {re.ukosnik.1} 301" in blok
    assert blok.index("redir @ukosnik") < blok.index("try_files")


def _strony():
    mapa = (PUBLIC / "sitemap.xml").read_text()
    for url in re.findall(r"<loc>https://sygnavo\.com/([^<]*)</loc>", mapa):
        plik = PUBLIC / (url + ".html" if url else "index.html")
        yield url, plik


def test_kazdy_adres_z_mapy_ma_plik_i_wlasny_tytul():
    tytuly = {}
    for url, plik in _strony():
        assert plik.exists(), url
        t = re.search(r"<title>(.*?)</title>", plik.read_text()).group(1)
        assert t not in tytuly, f"ten sam tytul: {url} i {tytuly[t]}"
        tytuly[t] = url
    assert len(tytuly) > 100


def test_glowna_ma_fraze_program_do_faktur():
    t = re.search(r"<title>(.*?)</title>", (PUBLIC / "index.html").read_text()).group(1)
    assert "program do faktur" in t.lower()


def test_darmowy_plan_na_stronie_zgadza_sie_z_programem():
    from app import features
    limit = features.PLAN_INVOICES["start"]
    txt = (PUBLIC / "darmowy-program-do-faktur.html").read_text()
    assert f"Do {limit} faktur w miesiącu" in txt
    assert f"więcej niż {limit} faktur" in txt
    for zakazane in ("30%", "2 miesiące gratis"):
        assert zakazane not in txt
