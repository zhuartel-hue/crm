"""Historia maili z Firmao: przeniesienie odebranych i wyslanych wiadomosci (tylko do odczytu, nic nie wysylamy).

Wejscie: plik JSON Lines (.jsonl albo .jsonl.gz) z tools/firmao_mails_export.py, jeden mail Firmao w linii
(dataFormat=LONG, z trescia). Uruchomienie na serwerze:

    python -m app.firmao_mails /root/firmao-maile.jsonl.gz --firma 5551859956 [--dry-run]
                               [--skrzynka 2=info@ipkam.pl]

Zasady:
- Kazda skrzynka Firmao (mailAccount) trafia do skrzynki Sygnavo firmy o tym samym adresie. Gdy jej nie ma,
  powstaje nieaktywna skrzynka-archiwum (bez serwera IMAP/SMTP): z niej nic sie nie wysyla i nic nie pobiera.
  Po podpieciu prawdziwej skrzynki (ten sam adres) historia zostaje w niej.
- Mail z Firmao ma w Sygnavo folder="firmao" i uid=<id w Firmao>, wiec ponowny import aktualizuje zamiast dublowac.
- Gdy ta sama wiadomosc przyszla juz przez IMAP (ten sam nadawca, temat i czas +-3 min), nie dublujemy jej.
  W druga strone robi to app/mail/service.py: mail z IMAP uzupelnia wiadomosc z Firmao (tresc, zalaczniki).
- Kontrahent: z powiazania w Firmao (customer/contact), inaczej po adresie e-mail; faktura po numerze w temacie.
- Pomijamy robocze (DRAFTS) i usuniete. Oznaczone w Firmao jako spam ida do folderu Spam.
"""
from __future__ import annotations

import argparse
import datetime as dt
import gzip
import json
import re
import sys
from collections import Counter, defaultdict
from typing import Iterable, Iterator

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Company, CompanyBrand, Contact, Contractor, Invoice, MailAccount, MailMessage

FOLDER = "firmao"
SPAM_TAGS = {"spam"}
MATCH_WINDOW = dt.timedelta(minutes=3)
HTML_RE = re.compile(r"<(html|body|div|p|br|table|span|a\s|img|font|b|strong)\b", re.I)


def read_rows(path: str) -> Iterator[dict]:
    """Czyta JSON Lines albo zwykla liste JSON (tez .gz), wiersz po wierszu, zeby nie zjesc pamieci."""
    opener = gzip.open if path.endswith(".gz") else open
    with opener(path, "rt", encoding="utf-8") as fh:
        first = fh.read(1)
        while first and first.isspace():
            first = fh.read(1)
        if first == "[":
            yield from json.loads(first + fh.read())
            return
        line = first + fh.readline()
        while line:
            line = line.strip()
            if line:
                yield json.loads(line)
            line = fh.readline()


def _local(v) -> dt.datetime | None:
    """Firmao podaje czas w UTC (2026-11-25T12:03:22Z); Sygnavo trzyma maile w czasie polskim bez strefy."""
    from .mail.service import LOCAL_TZ

    if not v:
        return None
    try:
        d = dt.datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except ValueError:
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=dt.timezone.utc)
    return d.astimezone(LOCAL_TZ).replace(tzinfo=None)


def _ref_id(v) -> int | None:
    if isinstance(v, dict):
        v = v.get("id")
    try:
        return int(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _addr_list(v) -> list[str]:
    if not v:
        return []
    if isinstance(v, str):
        v = re.split(r"[,;]", v)
    out = []
    for x in v:
        if isinstance(x, dict):
            x = x.get("email") or x.get("address") or x.get("label") or ""
        x = str(x).strip()
        if x:
            out.append(x)
    return out


def _bare(addr: str) -> str:
    from .mail.service import addresses

    found = addresses(addr)
    return found[0][1] if found else (addr.strip().lower() if "@" in addr else "")


def _bodies(r: dict) -> tuple[str, str]:
    """(tekst, html). Firmao w LONG podaje tresc w contentMarkdown (sprawdzone 29.11.2026), czasem w htmlContent/content."""
    from .mail.service import html_to_text

    html_body = ""
    for k in ("htmlContent", "contentHtml", "html"):
        if isinstance(r.get(k), str) and r[k].strip():
            html_body = r[k]
            break
    text = ""
    for k in ("content", "contentMarkdown", "textContent", "plainContent", "text", "body"):
        v = r.get(k)
        if isinstance(v, str) and v.strip():
            if HTML_RE.search(v):
                html_body = html_body or v
            else:
                text = v
            break
    if not text and html_body:
        text = html_to_text(html_body)
    return text, html_body


def _is_spam(r: dict) -> bool:
    for t in r.get("tags") or []:
        name = (t.get("label") or t.get("name") or "") if isinstance(t, dict) else str(t)
        if name.strip().lower() in SPAM_TAGS:
            return True
    return False


def account_emails(rows: Iterable[dict]) -> dict[int, tuple[str, str]]:
    """Adres kazdej skrzynki Firmao: najczestszy nadawca jej wyslanych (OUTBOX) albo odbiorca odebranych."""
    sent, got, labels = defaultdict(Counter), defaultdict(Counter), {}
    for r in rows:
        acc = r.get("mailAccount") or {}
        aid = _ref_id(acc)
        if aid is None:
            continue
        if isinstance(acc, dict) and acc.get("label"):
            labels[aid] = str(acc["label"])
        if isinstance(acc, dict) and "@" in str(acc.get("email") or ""):
            sent[aid][str(acc["email"]).lower()] += 1000
        if r.get("box") == "OUTBOX":
            a = _bare(str(r.get("sender") or ""))
            if a:
                sent[aid][a] += 1
        elif r.get("box") == "INBOX":
            for t in _addr_list(r.get("to")):
                a = _bare(t)
                if a:
                    got[aid][a] += 1
    out = {}
    for aid in set(sent) | set(got) | set(labels):
        best = (sent[aid] or got[aid]).most_common(1)
        if best:
            out[aid] = (best[0][0], labels.get(aid, ""))
    return out


class Importer:
    def __init__(self, db: Session, company: Company, mapping: dict[int, str] | None = None):
        from .mail import service as mail

        self.db, self.company, self.mail = db, company, mail
        self.mapping = dict(mapping or {})
        self.accounts: dict[int, MailAccount] = {}
        self.known: dict[int, dict[int, MailMessage | int]] = {}
        cid = company.id
        self.firms = {c.source_ref: c.id for c in db.scalars(select(Contractor).where(
            Contractor.company_id == cid, Contractor.source_ref.like("firmao:%")))}
        self.people = {p.source_ref: p.contractor_id for p in db.scalars(select(Contact).where(
            Contact.company_id == cid, Contact.source_ref.like("firmao:%")))}
        self.invoices = {}
        self.by_ref: dict[str, int] = {}
        self.inv_contractor: dict[int, int | None] = {}
        for i in db.scalars(select(Invoice).where(Invoice.company_id == cid, Invoice.number.is_not(None))):
            self.inv_contractor[i.id] = i.contractor_id
            if i.source_ref:
                self.by_ref[i.source_ref] = i.id
            key = re.sub(r"[^a-z0-9]", "", (i.number or "").lower())
            if len(key) >= 4:
                self.invoices.setdefault(key, i.id)
        self.by_email: dict[str, int | None] = {}
        self.stats = Counter()

    # --- skrzynki

    def account(self, firmao_id: int, label: str = "") -> MailAccount | None:
        if firmao_id in self.accounts:
            return self.accounts[firmao_id]
        email_ = (self.mapping.get(firmao_id) or "").lower()
        if not email_:
            return None
        acc = self.db.scalar(select(MailAccount).where(MailAccount.company_id == self.company.id,
                                                       MailAccount.email == email_).order_by(MailAccount.id))
        if acc is None:
            acc = MailAccount(company_id=self.company.id, email=email_, display_name=label or email_,
                              imap_host="", smtp_host="", username="", password_enc="", signature="",
                              active=False, sync_state="{}", last_error="")
            # Marka (logo w stopce) po nazwie domeny, np. skrzynka info@ipkam.pl -> marka "ipkam".
            stem = email_.rsplit("@", 1)[-1].split(".")[0]
            for b in self.db.scalars(select(CompanyBrand).where(CompanyBrand.company_id == self.company.id)):
                if len(stem) >= 3 and stem in (b.name or "").lower().replace(" ", ""):
                    acc.brand_id = b.id
                    break
            self.db.add(acc)
            self.db.flush()
            self.stats["skrzynki_nowe"] += 1
        self.accounts[firmao_id] = acc
        known = {}
        for m in self.db.scalars(select(MailMessage).where(MailMessage.account_id == acc.id,
                                                           MailMessage.folder == FOLDER,
                                                           MailMessage.uid.is_not(None))):
            known[m.uid] = m.id
        self.known[acc.id] = known
        return acc

    # --- powiazania

    def _contractor(self, r: dict, people: list[str]) -> int | None:
        cid = _ref_id(r.get("customer"))
        if cid is not None and f"firmao:{cid}" in self.firms:
            return self.firms[f"firmao:{cid}"]
        pid = _ref_id(r.get("contact"))
        if pid is not None and self.people.get(f"firmao:{pid}"):
            return self.people[f"firmao:{pid}"]
        for a in people:
            if a not in self.by_email:
                c = self.mail.contractor_for(self.db, [a], self.company.id)
                self.by_email[a] = c.id if c else None
            if self.by_email[a]:
                return self.by_email[a]
        return None

    def _invoice(self, subject: str, contractor_id: int | None = None) -> int | None:
        """"(tid N)" w temacie = faktura Firmao N (dokladnie); sam numer tylko, gdy kontrahent sie zgadza."""
        t = re.search(r"\(tid (\d+)\)", subject or "")
        if t and f"firmao:{t.group(1)}" in self.by_ref:
            return self.by_ref[f"firmao:{t.group(1)}"]
        for tok in re.findall(r"[0-9A-Za-z][0-9A-Za-z/\-_.]*[0-9]", subject or ""):
            key = re.sub(r"[^a-z0-9]", "", tok.lower())
            if key in self.invoices:
                iid = self.invoices[key]
                owner = self.inv_contractor.get(iid)
                if contractor_id and owner and owner != contractor_id:
                    continue
                return iid
        return None

    def _imap_twin(self, acc: MailAccount, direction: str, sender: str, subject: str, when: dt.datetime | None):
        if when is None:
            return None
        return self.db.scalar(select(MailMessage.id).where(
            MailMessage.account_id == acc.id, MailMessage.folder != FOLDER, MailMessage.direction == direction,
            MailMessage.from_addr == sender, MailMessage.subject == subject,
            MailMessage.date.between(when - MATCH_WINDOW, when + MATCH_WINDOW)).limit(1))

    # --- jeden mail

    def add(self, r: dict) -> None:
        fid = _ref_id(r.get("id"))
        box = str(r.get("box") or "").upper()
        if fid is None or r.get("deleted") or box not in ("INBOX", "OUTBOX"):
            self.stats["pominiete"] += 1
            return
        acc_ref = r.get("mailAccount") or {}
        acc = self.account(_ref_id(acc_ref) or 0, acc_ref.get("label", "") if isinstance(acc_ref, dict) else "")
        if acc is None:
            self.stats["bez_skrzynki"] += 1
            return
        direction = "in" if box == "INBOX" else "out"
        sender = _bare(str(r.get("sender") or ""))
        subject = str(r.get("subject") or "")[:500]
        when = _local(r.get("sentDate") or r.get("creationDate"))
        known = self.known[acc.id]
        existing = known.get(fid)
        if existing is None and self._imap_twin(acc, direction, sender, subject, when):
            self.stats["juz_z_imap"] += 1
            return
        text, html_body = _bodies(r)
        to = _addr_list(r.get("to"))
        cc = _addr_list(r.get("cc"))
        m = self.db.get(MailMessage, existing) if existing else None
        if m is None:
            m = MailMessage(account_id=acc.id, folder=FOLDER, uid=fid, direction=direction, message_id="",
                            in_reply_to="")
            self.db.add(m)
            self.stats["dodane"] += 1
        else:
            self.stats["zaktualizowane"] += 1
        m.direction = direction
        m.subject = subject
        m.from_addr = sender[:200]
        m.from_name = str(r.get("senderLabel") or "")[:200]
        m.to_addrs = ", ".join(to)
        m.cc_addrs = ", ".join(cc)
        m.date = when or m.date
        # Tresc tylko dopisujemy: jesli IMAP juz uzupelnil wiadomosc, nie nadpisujemy jej uboższa wersja z Firmao.
        if text and not (m.body_text or "").strip():
            m.body_text = text
        if html_body and not (m.body_html or "").strip():
            m.body_html = html_body
        m.body_text = m.body_text or ""
        m.body_html = m.body_html or ""
        m.firmao_attachment = bool(r.get("attachment"))  # plikow Firmao nie oddaje; widok maila mowi, ze zostaly w Firmao
        m.seen = bool(r.get("read", True)) or direction == "out"
        if _is_spam(r):
            m.box = "spam"
        elif m.box == "spam" and existing:
            m.box = ""
        elif not existing:
            m.box = ""
        people = [sender] if direction == "in" else [a for a in (_bare(x) for x in to + cc) if a]
        m.contractor_id = self._contractor(r, people) or m.contractor_id
        m.invoice_id = self._invoice(subject, m.contractor_id if direction == "in" else None) or m.invoice_id
        if not existing:
            self.db.flush()
            known[fid] = m.id
        if m.contractor_id:
            self.stats["z_kontrahentem"] += 1


def import_mails(db: Session, path: str, company: Company, mapping: dict[int, str] | None = None,
                 batch: int = 300, commit: bool = True, log=print) -> Counter:
    """Dwa przejscia po pliku: najpierw adresy skrzynek, potem maile partiami (commit co `batch`)."""
    found = account_emails(read_rows(path))
    full = {aid: e for aid, (e, _) in found.items()}
    full.update(mapping or {})
    for aid, e in sorted(full.items()):
        log(f"Skrzynka Firmao {aid} ({found.get(aid, ('', ''))[1]}) -> {e}")
    imp = Importer(db, company, full)
    for n, r in enumerate(read_rows(path), 1):
        imp.add(r)
        if n % batch == 0:
            if commit:
                db.commit()
            else:
                db.flush()
            log(f"  {n} … {dict(imp.stats)}")
    db.flush()
    return imp.stats


def mark_attachments(db: Session, path: str, company: Company) -> int:
    """Tylko znacznik "mial zalacznik w Firmao" dla juz zaimportowanych maili firmy (nic innego nie zmienia:
    przeczytane, kontrahent, tresc zostaja). Zwraca liczbe maili ze znacznikiem."""
    ids = {fid for r in read_rows(path) if r.get("attachment") and (fid := _ref_id(r.get("id"))) is not None}
    accs = [a.id for a in db.scalars(select(MailAccount).where(MailAccount.company_id == company.id))]
    n = 0
    for m in db.scalars(select(MailMessage).where(MailMessage.account_id.in_(accs), MailMessage.folder == FOLDER,
                                                  MailMessage.uid.is_not(None))):
        want = m.uid in ids
        if m.firmao_attachment != want:
            m.firmao_attachment = want
        n += want
    return n


# Obrazki z tresci/stopki: Firmao nie zawsze oznacza je jako DESCRIPTION, ale nazywa je MailImage1.png itd.
MAIL_IMAGE_RE = re.compile(r"^MailImage\d+\.(png|jpe?g|gif|bmp|webp)$", re.I)


def _safe_name(name: str) -> str:
    """Nazwa pliku na dysku: tak samo jak tools/firmao_mail_files.py bezpieczna_nazwa."""
    n = name.replace("/", "_").replace("\\", "_").strip() or "plik"
    return "_" + n if n.startswith(".") else n


def add_files(db: Session, folder: str, company: Company, only: int | None = None,
              with_images: bool = False) -> Counter:
    """Pliki zalacznikow pobrane z Firmao (tools/firmao_mail_files.py pobierz) dopina do maili firmy.

    Katalog: lista.jsonl (nazwy i rozmiary z Firmao) + <id Firmao>/<nazwa>. Mail szukamy po folder="firmao"
    i uid=<id Firmao> w skrzynkach TEJ firmy (marki osobno). Ponowne uruchomienie niczego nie dubluje:
    plik o tej samej nazwie w mailu (np. juz z IMAP) jest pomijany.
    Obrazki osadzone w tresci (stopki, logo) domyslnie pomijamy. Pliki > 15 MB zostaja w Firmao (jak w IMAP).
    """
    import os
    from .mail.service import MAX_ATTACHMENT
    from .models import MailAttachment

    stats: Counter = Counter()
    accs = [a.id for a in db.scalars(select(MailAccount).where(MailAccount.company_id == company.id))]
    with open(os.path.join(folder, "lista.jsonl"), encoding="utf-8") as fh:
        rows = [json.loads(line) for line in fh if line.strip()]
    for r in rows:
        fid = int(r["fid"])
        if only is not None and fid != only:
            continue
        m = db.scalar(select(MailMessage).where(MailMessage.account_id.in_(accs), MailMessage.folder == FOLDER,
                                                MailMessage.uid == fid))
        if m is None:
            stats["brak_maila"] += 1
            continue
        have = {a.filename for a in m.attachments}
        for f in r["files"]:
            if (f.get("inline") or MAIL_IMAGE_RE.match(str(f["name"]))) and not with_images:
                stats["obrazki_pominiete"] += 1
                continue
            name = str(f["name"])[:300]
            if name in have:
                stats["juz_byly"] += 1
                continue
            size = int(f.get("fileSize") or 0)
            if size > MAX_ATTACHMENT:
                stats["za_duze"] += 1
                continue
            path = os.path.join(folder, str(fid), _safe_name(f["name"]))
            if not os.path.exists(path) or os.path.getsize(path) != size:
                stats["nie_pobrane"] += 1
                continue
            with open(path, "rb") as pf:
                data = pf.read()
            att = MailAttachment(filename=name, content_type=(f.get("contentType") or "application/octet-stream")[:100],
                                 size=len(data), inline=False)
            att.data = data
            m.attachments.append(att)
            have.add(name)
            stats["dodane"] += 1
        db.flush()
    return stats


def main(argv=None) -> int:
    from .db import SessionLocal

    ap = argparse.ArgumentParser(prog="python -m app.firmao_mails")
    ap.add_argument("plik")
    ap.add_argument("--firma", required=True, help="NIP firmy w Sygnavo")
    ap.add_argument("--skrzynka", action="append", default=[], metavar="ID=ADRES",
                    help="adres skrzynki Firmao, gdy nie da sie go odczytac, np. 2=info@ipkam.pl")
    ap.add_argument("--dry-run", action="store_true", help="przelicz i wycofaj (nic nie zapisze)")
    ap.add_argument("--tylko-zalaczniki", action="store_true",
                    help="tylko znacznik 'mial zalacznik w Firmao' w juz zaimportowanych mailach (nic innego nie zmienia)")
    ap.add_argument("--zalaczniki", metavar="KATALOG",
                    help="dopnij pliki pobrane z Firmao (tools/firmao_mail_files.py pobierz); plik = pierwszy argument ignorowany")
    ap.add_argument("--id", type=int, help="z --zalaczniki: tylko ten mail Firmao")
    ap.add_argument("--z-obrazkami", action="store_true", help="z --zalaczniki: tez obrazki osadzone w tresci")
    a = ap.parse_args(argv)
    mapping = {}
    for s in a.skrzynka:
        k, _, v = s.partition("=")
        if not k.strip().isdigit() or "@" not in v:
            print(f"--skrzynka: podaj ID=ADRES, a jest „{s}”", file=sys.stderr)
            return 2
        mapping[int(k)] = v.strip().lower()
    nip = re.sub(r"\D", "", a.firma)
    with SessionLocal() as db:
        company = db.scalar(select(Company).where(Company.nip == nip))
        if company is None:
            print(f"Nie ma firmy z NIP {nip}.", file=sys.stderr)
            return 2
        print(f"Firma: {company.short_name} ({company.nip})")
        if a.zalaczniki:
            stats = add_files(db, a.zalaczniki, company, a.id, a.z_obrazkami)
            print(f"Pliki z Firmao: {dict(stats)}")
            if a.dry_run:
                db.rollback()
                print("PROBA: nic nie zapisano.")
            else:
                db.commit()
                print("Zapisano.")
            return 0
        if a.tylko_zalaczniki:
            n = mark_attachments(db, a.plik, company)
            print(f"Maile z załącznikiem w Firmao: {n}")
            if a.dry_run:
                db.rollback()
                print("PROBA: nic nie zapisano.")
            else:
                db.commit()
                print("Zapisano.")
            return 0
        stats = import_mails(db, a.plik, company, mapping, commit=not a.dry_run)
        print(f"Wynik: {dict(stats)}")
        if a.dry_run:
            db.rollback()
            print("PROBA: nic nie zapisano.")
        else:
            db.commit()
            print("Zapisano.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
