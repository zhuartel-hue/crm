#!/usr/bin/env python3
"""Zalaczniki maili z Firmao (TYLKO ODCZYT: same zapytania GET, w Firmao nic sie nie zmienia).

Firmao REST API (sprawdzone 3.12.2026 na 5 plikach, bajt w bajt):
  GET mail/{id}/documents            -> lista plikow maila (name, contentType, fileSize, documentOrigin)
  GET mail/{id}/documents/{nazwa}    -> JSON {"href": podpisany adres S3}; adres wazny ok. 1 minuty
  GET <href> (bez logowania)         -> plik

Tryby (wszystkie wznawialne: przerwany przebieg zaczyna od miejsca, w ktorym skonczyl):

    python3 tools/firmao_mail_files.py lista      # tylko lista plikow -> lista.jsonl (1 zapytanie na mail)
    python3 tools/firmao_mail_files.py podsumuj   # liczby i rozmiary z lista.jsonl (bez zapytan)
    python3 tools/firmao_mail_files.py pobierz [--id 37330] [--bez-obrazkow]
                                                  # pliki -> <katalog>/<id Firmao>/<nazwa> (1 zapytanie na plik)

Kolejnosc: najpierw odebrane (box INBOX), potem wyslane; w kazdej od najnowszych.
Limit Firmao Enterprise: 10 000 zapytan dziennie i 60 na minute. Skrypt robi najwyzej 1 zapytanie na 2 s
i konczy po --limit-zapytan (domyslnie 9 000), zeby zostawic zapas; nastepnego dnia uruchom ponownie.
Import do Sygnavo: python -m app.firmao_mails <eksport> --firma <NIP> --zalaczniki <katalog>.
"""
from __future__ import annotations

import argparse
import gzip
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from firmao_export import Firmao, read_credentials  # noqa: E402

ODSTEP = 2.0  # sekundy miedzy zapytaniami do API Firmao (uprzejmie, ponizej limitu 60/min)
MAX_PLIK = 15 * 1024 * 1024  # wiekszych Sygnavo nie trzyma (jak przy IMAP: app/mail/service.py MAX_ATTACHMENT)


def maile_z_zalacznikiem(eksport: Path) -> list[tuple[int, str]]:
    """(id Firmao, INBOX/OUTBOX) maili z flaga attachment; odebrane najpierw, od najnowszych."""
    out = []
    with gzip.open(eksport, "rt", encoding="utf-8") as fh:
        for line in fh:
            if not line.strip():
                continue
            r = json.loads(line)
            box = str(r.get("box") or "").upper()
            if r.get("attachment") and not r.get("deleted") and box in ("INBOX", "OUTBOX"):
                try:
                    out.append((int(r["id"]), box))
                except (KeyError, TypeError, ValueError):
                    pass
    out.sort(key=lambda t: (t[1] != "INBOX", -t[0]))
    return out


def czytaj_liste(plik: Path) -> dict[int, dict]:
    wynik: dict[int, dict] = {}
    if plik.exists():
        for line in plik.read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                wynik[int(r["fid"])] = r
    return wynik


def obrazek_w_tresci(d: dict) -> bool:
    origin = d.get("documentOrigin") or {}
    return isinstance(origin, dict) and origin.get("originType") == "DESCRIPTION"


class Api:
    def __init__(self, cred: dict, limit: int):
        self.f = Firmao(cred["FIRMAO_ORG"], cred["FIRMAO_LOGIN"], cred["FIRMAO_PASSWORD"])
        self.limit = limit
        self.ostatnie = 0.0

    def get(self, endpoint: str, params: dict) -> dict:
        if self.f.calls >= self.limit:
            raise LimitError
        czekaj = ODSTEP - (time.monotonic() - self.ostatnie)
        if czekaj > 0:
            time.sleep(czekaj)
        self.ostatnie = time.monotonic()
        return self.f.get(endpoint, params)


class LimitError(Exception):
    pass


def lista(api: Api, maile: list[tuple[int, str]], plik: Path) -> None:
    znane = czytaj_liste(plik)
    do_zrobienia = [(fid, box) for fid, box in maile if fid not in znane]
    print(f"Maili z załącznikiem: {len(maile)}, już sprawdzonych: {len(znane)}, zostało: {len(do_zrobienia)}")
    with plik.open("a", encoding="utf-8") as fh:
        for n, (fid, box) in enumerate(do_zrobienia, 1):
            try:
                d = api.get(f"mail/{fid}/documents", {"limit": 200, "sort": "name", "dir": "ASC",
                                                      "dataFormat": "MEDIUM"})
            except LimitError:
                print(f"\nDzienny limit zapytań ({api.limit}) osiągnięty. Uruchom ponownie jutro.")
                return
            except (RuntimeError, OSError) as e:  # OSError: tez TimeoutError przy czytaniu odpowiedzi Firmao
                print(f"\nmail {fid}: {e} (pominięty w tym przebiegu, wróci przy następnym)", file=sys.stderr)
                time.sleep(30)
                continue
            rows = d.get("date")
            if rows is None:
                rows = d.get("data") or []
            pliki = [{"name": str(x.get("name") or ""), "contentType": str(x.get("contentType") or ""),
                      "fileSize": int(x.get("fileSize") or 0), "inline": obrazek_w_tresci(x)}
                     for x in rows if x.get("isFile", True) and x.get("name")]
            fh.write(json.dumps({"fid": fid, "box": box, "files": pliki}, ensure_ascii=False) + "\n")
            fh.flush()
            if n % 50 == 0:
                print(f"\r  sprawdzone: {n} / {len(do_zrobienia)}", end="", flush=True)
    print("\nLista kompletna.")


def _mb(b: int) -> str:
    return f"{b / 1024 / 1024:,.1f} MB".replace(",", " ")


def podsumuj(maile: list[tuple[int, str]], plik: Path) -> None:
    znane = czytaj_liste(plik)
    print(f"Sprawdzone maile: {len(znane)} z {len(maile)}")
    for box, nazwa in (("INBOX", "Odebrane"), ("OUTBOX", "Wysłane")):
        rows = [r for r in znane.values() if r["box"] == box]
        pl = [f for r in rows for f in r["files"]]
        zal = [f for f in pl if not f["inline"]]
        obr = [f for f in pl if f["inline"]]
        duze = [f for f in pl if f["fileSize"] > MAX_PLIK]
        print(f"{nazwa}: maile {len(rows)}, załączniki {len(zal)} ({_mb(sum(f['fileSize'] for f in zal))}), "
              f"obrazki w treści {len(obr)} ({_mb(sum(f['fileSize'] for f in obr))}), "
              f"powyżej 15 MB: {len(duze)} ({_mb(sum(f['fileSize'] for f in duze))}), "
              f"maile bez plików: {sum(1 for r in rows if not r['files'])}")
    wszystkie = [f for r in znane.values() for f in r["files"]]
    print(f"Razem: {len(wszystkie)} plików, {_mb(sum(f['fileSize'] for f in wszystkie))}")


def _pobierz_s3(href: str, cel: Path) -> int:
    tmp = cel.with_name(cel.name + ".part")
    req = urllib.request.Request(href, headers={"User-Agent": "sygnavo-export/1.0"})
    with urllib.request.urlopen(req, timeout=300) as r, tmp.open("wb") as fh:
        n = 0
        while chunk := r.read(1 << 16):
            fh.write(chunk)
            n += len(chunk)
    tmp.replace(cel)
    return n


def bezpieczna_nazwa(name: str) -> str:
    n = name.replace("/", "_").replace("\\", "_").strip() or "plik"
    return "_" + n if n.startswith(".") else n


def pobierz(api: Api, plik: Path, katalog: Path, tylko: int | None, bez_obrazkow: bool) -> None:
    znane = czytaj_liste(plik)
    kolejka = [r for r in znane.values() if tylko is None or r["fid"] == tylko]
    kolejka.sort(key=lambda r: (r["box"] != "INBOX", -r["fid"]))
    zrobione = pominiete = bledy = 0
    for r in kolejka:
        for f in r["files"]:
            if bez_obrazkow and f["inline"]:
                continue
            if f["fileSize"] > MAX_PLIK:
                pominiete += 1
                continue
            cel = katalog / str(r["fid"]) / bezpieczna_nazwa(f["name"])
            if cel.exists() and cel.stat().st_size == f["fileSize"]:
                continue  # juz pobrany (wznawianie)
            cel.parent.mkdir(parents=True, exist_ok=True)
            try:
                d = api.get(f"mail/{r['fid']}/documents/{urllib.parse.quote(f['name'], safe='')}",
                            {"preview": "false"})
                n = _pobierz_s3(str(d["href"]), cel)  # od razu: adres wazny ok. minuty
            except LimitError:
                print(f"\nDzienny limit zapytań ({api.limit}) osiągnięty. Pobrane teraz: {zrobione}. Uruchom jutro.")
                return
            except (RuntimeError, KeyError, OSError, urllib.error.URLError) as e:
                bledy += 1
                print(f"\nmail {r['fid']} {f['name']}: {e}", file=sys.stderr)
                continue
            if n != f["fileSize"]:
                bledy += 1
                print(f"\nmail {r['fid']} {f['name']}: rozmiar {n} zamiast {f['fileSize']}", file=sys.stderr)
                cel.unlink(missing_ok=True)
                continue
            zrobione += 1
            if zrobione % 25 == 0:
                print(f"\r  pobrane: {zrobione}", end="", flush=True)
    print(f"\nKoniec. Pobrane teraz: {zrobione}, pominięte >15 MB: {pominiete}, błędy: {bledy}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("tryb", choices=["lista", "podsumuj", "pobierz"])
    ap.add_argument("--plik", default="~/Documents/AI/firmao-api.txt")
    ap.add_argument("--eksport", default="~/Documents/AI/firmao-eksport/maile.jsonl.gz")
    ap.add_argument("--katalog", default="~/Documents/AI/firmao-eksport/zalaczniki")
    ap.add_argument("--limit-zapytan", type=int, default=9000)
    ap.add_argument("--id", type=int, help="tylko ten mail Firmao (pobierz)")
    ap.add_argument("--bez-obrazkow", action="store_true", help="pomin obrazki osadzone w tresci (stopki, logo)")
    a = ap.parse_args()
    katalog = Path(os.path.expanduser(a.katalog))
    katalog.mkdir(parents=True, exist_ok=True)
    lista_plik = katalog / "lista.jsonl"
    maile = maile_z_zalacznikiem(Path(os.path.expanduser(a.eksport)))
    if a.tryb == "podsumuj":
        podsumuj(maile, lista_plik)
        return
    api = Api(read_credentials(Path(os.path.expanduser(a.plik))), a.limit_zapytan)
    if a.tryb == "lista":
        lista(api, maile, lista_plik)
        podsumuj(maile, lista_plik)
    else:
        pobierz(api, lista_plik, katalog, a.id, a.bez_obrazkow)
    print(f"Zapytań do API w tym przebiegu: {api.f.calls}")


if __name__ == "__main__":
    main()
