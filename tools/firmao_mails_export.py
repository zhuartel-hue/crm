#!/usr/bin/env python3
"""Eksport historii maili z Firmao razem z trescia (TYLKO ODCZYT: same zapytania GET, nic nie wysyla).

    python3 tools/firmao_mails_export.py [--plik ~/Documents/AI/firmao-api.txt]
                                         [--cel ~/Documents/AI/firmao-eksport/maile.jsonl.gz] [--test]

Pobiera /mails z dataFormat=LONG (z trescia), 100 na strone, jeden mail w linii (JSON Lines, gzip).
--test pobiera jeden mail i wypisuje tylko nazwy jego pol oraz dlugosc tresci (bez danych), zeby sprawdzic,
w ktorym polu Firmao oddaje tresc. Import w Sygnavo: python -m app.firmao_mails <plik> --firma <NIP>.
Ok. 18 300 maili = ok. 370 zapytan (limit Firmao: 60 na minute, dziennie 10 000 w Enterprise).
"""
from __future__ import annotations

import argparse
import gzip
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from firmao_export import Firmao, read_credentials  # noqa: E402

# Pola, ktorych import nie uzywa (ciezkie albo wewnetrzne Firmao).
DROP = {"observers", "permissions", "documentAccess", "changes", "history", "thumbnail", "images", "customFields"}


def slim(r: dict) -> dict:
    return {k: v for k, v in r.items() if k not in DROP and v not in (None, "", [], {})}


def pobierz(api, params: dict, proby: int = 5) -> dict:
    """GET z ponowieniem przy przekroczeniu czasu lub zerwanym polaczeniu (Firmao bywa wolne)."""
    import time
    for i in range(proby):
        try:
            return api.get("mails", params)
        except (TimeoutError, OSError) as e:
            if i == proby - 1:
                raise
            print(f"\nponawiam po bledzie: {e}", file=sys.stderr)
            time.sleep(5 * (i + 1))
    return {}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--plik", default="~/Documents/AI/firmao-api.txt")
    ap.add_argument("--cel", default="~/Documents/AI/firmao-eksport/maile.jsonl.gz")
    ap.add_argument("--limit", type=int, default=50)  # Firmao przy dataFormat=LONG oddaje najwyzej 50
    ap.add_argument("--test", action="store_true")
    a = ap.parse_args()
    cred = read_credentials(Path(os.path.expanduser(a.plik)))
    api = Firmao(cred["FIRMAO_ORG"], cred["FIRMAO_LOGIN"], cred["FIRMAO_PASSWORD"])
    params = {"sort": "id", "dir": "ASC", "dataFormat": "LONG"}
    if a.test:
        d = api.get("mails", {**params, "start": 0, "limit": 1, "sort": "id", "dir": "DESC"})
        rows = d.get("date") or d.get("data") or []
        print(f"Maili w Firmao (totalSize): {d.get('totalSize')}")
        for r in rows:
            for k in sorted(r):
                v = r[k]
                size = f" ({len(v)} znakow)" if isinstance(v, str) else ""
                print(f"  {k}: {type(v).__name__}{size}")
        return
    out = Path(os.path.expanduser(a.cel))
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(out.suffix + ".tmp")
    n = start = 0
    with gzip.open(tmp, "wt", encoding="utf-8") as fh:
        while True:
            d = pobierz(api, {**params, "start": start, "limit": a.limit})
            page = d.get("date")
            if page is None:
                page = d.get("data") or []
            for r in page:
                fh.write(json.dumps(slim(r), ensure_ascii=False) + "\n")
            n += len(page)
            total = d.get("totalSize", -1)
            print(f"\rmaile: {n}" + (f" / {total}" if isinstance(total, int) and total >= 0 else ""), end="", flush=True)
            # Konczymy na pustej stronie albo po totalSize (Firmao moze oddac mniej niz limit na stronie).
            if not page or (isinstance(total, int) and total >= 0 and n >= total):
                break
            start += len(page)
    os.replace(tmp, out)
    os.chmod(out, 0o600)
    print(f"\nZapisano {n} maili do {out} ({out.stat().st_size // 1024} KB), zapytan: {api.calls}")


if __name__ == "__main__":
    main()
