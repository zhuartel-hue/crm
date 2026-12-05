"""Poczta firm: pobieranie przez IMAP, wysylka przez SMTP, powiazanie z kontrahentami i fakturami.

- Odbior: INBOX i folder wyslanych (flaga \\Sent z LIST, inaczej typowe nazwy). Pierwsze pobranie
  bierze wiadomosci z ostatnich FIRST_SYNC_DAYS dni (najwyzej FIRST_SYNC_MAX), potem tylko nowe UID.
  Na serwerze niczego nie zmieniamy (BODY.PEEK, folder otwarty tylko do odczytu).
- Starsza historia: przy kazdym pobraniu dociagamy w tle kolejna paczke (BACKFILL_BATCH) starszych maili, az do
  poczatku skrzynki. Gdy serwer ma folder "wszystkie" (Gmail: [Gmail]/All Mail), bierzemy go zamiast INBOX i
  wyslanych, bo w Gmailu zarchiwizowane maile nie sa w INBOX; kierunek ustalamy po nadawcy. Zalaczniki starych
  maili zapisujemy bez tresci i pobieramy z serwera dopiero przy otwarciu (fetch_attachment).
- Wysylka: SMTP (SSL albo STARTTLS); kopia trafia do folderu wyslanych przez IMAP APPEND
  (Gmail robi to sam, wiec dla Gmaila pomijamy).
- Kontrahent: po adresie e-mail (pole e-mail kontrahenta moze miec kilka adresow po przecinku).
  Faktura: numer faktury tej firmy w temacie.
- Alias (np. Google Workspace: info@sygnavo.com jako alias konta info@margotsystem.com): skrzynka, w ktorej
  adres e-mail rozni sie od loginu (login tez jest adresem), jest osobna skrzynka w Sygnavo. Pobiera tylko
  maile wyslane na ten adres (To/Cc/Delivered-To/X-Original-To...) i wyslane z tego adresu; wysyla z tym
  adresem w polu Od (w Gmailu wymaga aliasu "Wyslij jako"). Skrzynka glowna z tym samym loginem pomija
  maile, ktore trafily tylko na alias, wiec kazdy mail jest w jednym miejscu.
"""
from __future__ import annotations

import datetime as dt
import email
import email.policy
import email.utils
import html
import imaplib
import json
import re
import smtplib
import ssl
import time
from email.message import EmailMessage
from html.parser import HTMLParser

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import clock
from .. import brands, config, secretbox
from . import dsn
from ..mail_templates import LOGO_MARK
from ..models import Company, Contact, Contractor, Invoice, MailAccount, MailAttachment, MailBlock, MailMessage

from zoneinfo import ZoneInfo

LOCAL_TZ = ZoneInfo("Europe/Warsaw")
FIRST_SYNC_DAYS = 60
FIRST_SYNC_MAX = 300
BATCH_MAX = 200
BACKFILL_BATCH = 150
ALL_NAMES = ("[Gmail]/All Mail", "[Gmail]/Wszystkie", "[Google Mail]/All Mail")
MAX_ATTACHMENT = 15 * 1024 * 1024
SENT_NAMES = ("Sent", "INBOX.Sent", "Sent Items", "Sent Messages", "Wysłane", "INBOX.Wysłane", "[Gmail]/Sent Mail")

# Do testow: fabryki polaczen mozna podmienic.
imap_factory = None
smtp_factory = None


class MailError(Exception):
    pass


# ------------------------------------------------------------------ pomocnicze

def _utcnow() -> dt.datetime:
    """Czas lokalny (Polska) bez strefy: tak zapisujemy daty wiadomosci i pobrania."""
    return dt.datetime.now(LOCAL_TZ).replace(tzinfo=None)


class _Text(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "head", "title"):
            self.skip += 1
        elif tag in ("br", "p", "div", "tr", "li", "h1", "h2", "h3", "table"):
            self.out.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "head", "title") and self.skip:
            self.skip -= 1
        elif tag in ("p", "div", "tr", "li", "table"):
            self.out.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.out.append(data)


def html_to_text(s: str) -> str:
    p = _Text()
    try:
        p.feed(s or "")
        p.close()
    except Exception:  # noqa: BLE001
        return re.sub(r"<[^>]+>", " ", s or "")
    text = "".join(p.out)
    text = re.sub(r"[ \t\xa0]+", " ", text)
    return re.sub(r"\n\s*\n\s*\n+", "\n\n", text).strip()


# Imap folder names: modified UTF-7 (RFC 3501 5.1.3)
def _imap_utf7_decode(s: str) -> str:
    def dec(m):
        part = m.group(1)
        if part == "":
            return "&"
        import base64
        b = part.replace(",", "/")
        b += "=" * (-len(b) % 4)
        return base64.b64decode(b).decode("utf-16-be")
    return re.sub(r"&([^-]*)-", dec, s)


def _imap_utf7_encode(s: str) -> str:
    import base64
    out, buf = [], ""

    def flush():
        nonlocal buf
        if buf:
            out.append("&" + base64.b64encode(buf.encode("utf-16-be")).decode().rstrip("=").replace("/", ",") + "-")
            buf = ""
    for ch in s:
        if 0x20 <= ord(ch) <= 0x7E:
            flush()
            out.append("&-" if ch == "&" else ch)
        else:
            buf += ch
    flush()
    return "".join(out)


def _quote(folder: str) -> str:
    enc = _imap_utf7_encode(folder)
    return '"' + enc.replace("\\", "\\\\").replace('"', '\\"') + '"'


def addresses(value: str) -> list[tuple[str, str]]:
    return [(n, a.lower()) for n, a in email.utils.getaddresses([value or ""]) if a and "@" in a]


def _emails_of(contractor_email: str) -> list[str]:
    return [e.strip().lower() for e in re.split(r"[,;\s]+", contractor_email or "") if "@" in e]


def contractor_for(db: Session, emails: list[str], company_id: int) -> Contractor | None:
    wanted = {e.lower() for e in emails}
    if not wanted:
        return None
    for c in db.scalars(select(Contractor).where(Contractor.company_id == company_id,
                                                 (Contractor.email != "") | (Contractor.invoice_email != ""))):
        if wanted & set(_emails_of(c.email) + _emails_of(c.invoice_email)):
            return c
    # Adres osoby kontaktowej tez wskazuje jej firme.
    for p in db.scalars(select(Contact).where(Contact.company_id == company_id, Contact.email != "", Contact.contractor_id.is_not(None))):
        if wanted & set(_emails_of(p.email)):
            return p.contractor
    return None


def list_contractors(db: Session, company_id: int, rows) -> dict[int, Contractor]:
    """Kontrahent kazdego maila na liscie poczty (kolumna "Kontrahent", wlasciciel 3.12.2026): przypisany do maila,
    a gdy nie ma, rozpoznany po adresie teraz, wg tych samych zasad co przy pobieraniu (contractor_for): odebrany po
    nadawcy, wyslany po odbiorcach (Do, potem DW). Adres kontrahenta lub jego faktur wygrywa z adresem osoby
    kontaktowej. Tylko kontrahenci tej samej firmy. Nic nie zapisuje."""
    out: dict[int, Contractor] = {}
    todo = []
    for m in rows:
        if m.contractor_id and m.contractor is not None and m.contractor.company_id == company_id:
            out[m.id] = m.contractor
        else:
            todo.append(m)
    if not todo:
        return out
    by_addr: dict[str, Contractor] = {}
    for c in db.scalars(select(Contractor).where(Contractor.company_id == company_id,
                                                 (Contractor.email != "") | (Contractor.invoice_email != ""))
                        .order_by(Contractor.id)):
        for e in _emails_of(c.email) + _emails_of(c.invoice_email):
            by_addr.setdefault(e, c)
    people: dict[str, Contractor] = {}
    for email_, c in db.execute(select(Contact.email, Contractor).join(Contractor, Contact.contractor_id == Contractor.id)
                                .where(Contact.company_id == company_id, Contractor.company_id == company_id,
                                       Contact.email != "").order_by(Contact.id)).all():
        for e in _emails_of(email_):
            people.setdefault(e, c)
    for m in todo:
        wanted = [(m.from_addr or "").lower()] if m.direction == "in" else \
            [a for _, a in addresses(m.to_addrs) + addresses(m.cc_addrs)]
        hit = next((by_addr[a] for a in wanted if a in by_addr), None) or \
            next((people[a] for a in wanted if a in people), None)
        if hit is not None:
            out[m.id] = hit
    return out


_FIRMAO_TID = re.compile(r"\(tid (\d+)\)")


def invoice_for(db: Session, company_id: int, subject: str, contractor_id: int | None = None) -> Invoice | None:
    """Faktura, ktorej dotyczy mail. "(tid N)" z Firmao wskazuje fakture dokladnie (firmao:N). Sam numer w temacie
    wystarcza tylko, gdy kontrahent maila jest nabywca tej faktury (albo mail nie ma kontrahenta): inaczej np. faktura
    dostawcy o tym samym numerze przypielaby sie do naszej."""
    from ..bank.service import _compact, _number_in_title

    t = _FIRMAO_TID.search(subject or "")
    if t:
        inv = db.scalar(select(Invoice).where(Invoice.company_id == company_id, Invoice.source_ref == f"firmao:{t.group(1)}"))
        if inv is not None:
            return inv
    subj = _compact(subject)
    if not subj:
        return None
    found = [i for i in db.scalars(select(Invoice).where(Invoice.company_id == company_id, Invoice.number.is_not(None)))
             if _number_in_title(i, subj)]
    if contractor_id:
        found = [i for i in found if i.contractor_id in (None, contractor_id)]
    found.sort(key=lambda i: -len(i.number or ""))
    return found[0] if found else None


def _password(acc: MailAccount) -> str:
    pw = secretbox.open_(acc.password_enc)
    if not pw:
        raise MailError("Brak hasła do skrzynki. Wpisz je w Ustawieniach poczty.")
    return pw


def _state(acc: MailAccount) -> dict:
    try:
        return json.loads(acc.sync_state or "{}")
    except ValueError:
        return {}


# ------------------------------------------------------------------ IMAP

def connect_imap(acc: MailAccount):
    if config.TEST_PANEL:
        raise MailError(config.TEST_PANEL_MSG)
    if imap_factory is not None:
        return imap_factory(acc)
    try:
        m = imaplib.IMAP4_SSL(acc.imap_host, acc.imap_port or 993, ssl_context=ssl.create_default_context(), timeout=30)
        m.login(acc.username or acc.email, _password(acc))
        return m
    except (imaplib.IMAP4.error, OSError) as e:
        raise MailError(f"IMAP {acc.imap_host}: {e}") from e


SPAM_NAMES = ("[Gmail]/Spam", "Spam", "Junk", "INBOX.Spam", "INBOX.Junk", "Junk E-mail", "Junk Email")


def sent_folder(m) -> str | None:
    return _special_folder(m, "\\sent", SENT_NAMES)


def all_folder(m) -> str | None:
    return _special_folder(m, "\\all", ALL_NAMES)


def spam_folder(m) -> str | None:
    return _special_folder(m, "\\junk", SPAM_NAMES)


def _special_folder(m, flag: str, fallback: tuple[str, ...]) -> str | None:
    typ, data = m.list()
    if typ != "OK":
        return None
    names = []
    for raw in data or []:
        line = raw.decode(errors="replace") if isinstance(raw, bytes) else str(raw)
        mm = re.match(r'\((?P<flags>[^)]*)\) (?:"[^"]*"|NIL) (?P<name>.+)$', line)
        if not mm:
            continue
        name = mm.group("name").strip()
        if name.startswith('"') and name.endswith('"'):
            name = name[1:-1].replace('\\"', '"').replace("\\\\", "\\")
        name = _imap_utf7_decode(name)
        if flag in mm.group("flags").lower():
            return name
        names.append(name)
    for cand in fallback:
        for n in names:
            if n.lower() == cand.lower():
                return n
    return None


def _content_id(part) -> str:
    """Content-ID czesci maila bez nawiasow <> (do odnosnikow cid: w tresci HTML)."""
    v = str(part.get("Content-ID") or "").strip()
    return v[1:-1].strip()[:300] if v.startswith("<") and v.endswith(">") else v[:300]


def _inline(cid: str, html_body: str) -> bool:
    return bool(cid) and ("cid:" + cid).lower() in (html_body or "").lower()


def _parse(raw: bytes):
    msg = email.message_from_bytes(raw, policy=email.policy.default)
    text = html_body = ""
    atts = []
    for part in msg.walk():
        if part.is_multipart():
            continue
        disp = part.get_content_disposition()
        ctype = part.get_content_type()
        cid = _content_id(part)
        if disp == "attachment" or (disp == "inline" and part.get_filename()) or (
                part.get_filename() and ctype not in ("text/plain", "text/html")) or (
                cid and part.get_content_maintype() not in ("text", "multipart", "message")):
            payload = part.get_payload(decode=True) or b""
            name = part.get_filename() or ("obraz." + (part.get_content_subtype() or "bin") if cid else "zalacznik")
            atts.append((name, ctype, len(payload), payload if len(payload) <= MAX_ATTACHMENT else None, cid))
            continue
        try:
            content = part.get_content()
        except (LookupError, UnicodeDecodeError, KeyError):
            payload = part.get_payload(decode=True) or b""
            content = payload.decode("utf-8", "replace")
        if ctype == "text/plain" and not text:
            text = content
        elif ctype == "text/html" and not html_body:
            html_body = content
    if not text.strip() and html_body:
        text = html_to_text(html_body)
    try:
        date = email.utils.parsedate_to_datetime(str(msg.get("Date"))) if msg.get("Date") else None
        if date is not None and date.tzinfo is not None:
            date = date.astimezone(LOCAL_TZ).replace(tzinfo=None)
    except (TypeError, ValueError):
        date = None
    return msg, text, html_body, atts, date


def _hdr(msg, name: str) -> str:
    try:
        v = msg.get(name)
        return str(v) if v is not None else ""
    except Exception:  # noqa: BLE001  (zle zakodowany naglowek)
        return ""


RECIPIENT_HEADERS = ("To", "Cc", "Delivered-To", "X-Original-To", "Envelope-To", "X-Envelope-To",
                     "X-Forwarded-To", "X-Gm-Original-To", "Resent-To")


def alias_address(acc: MailAccount) -> str | None:
    """Adres aliasu, gdy skrzynka loguje sie na inne konto (login jest innym adresem e-mail)."""
    login = (acc.username or "").strip().lower()
    addr = (acc.email or "").strip().lower()
    if "@" in login and "@" in addr and login != addr:
        return addr
    return None


def _header_addrs(msg, names) -> set[str]:
    out: set[str] = set()
    for name in names:
        try:
            values = msg.get_all(name) or []
        except Exception:  # noqa: BLE001
            values = []
        for v in values:
            for _, a in email.utils.getaddresses([str(v)]):
                if a:
                    out.add(a.strip().lower())
    return out


def sibling_aliases(db: Session, acc: MailAccount) -> set[str]:
    """Aliasy z tym samym kontem logowania (ten sam serwer IMAP i login) co skrzynka glowna."""
    if alias_address(acc) or not acc.imap_host:
        return set()
    login = (acc.username or acc.email or "").strip().lower()
    # Tylko firmy tej samej organizacji (to samo konto pocztowe moze obslugiwac dwie firmy jednego wlasciciela).
    company = db.get(Company, acc.company_id) if acc.company_id else None
    if company is not None and company.organisation_id:
        companies = select(Company.id).where(Company.organisation_id == company.organisation_id)
    else:
        companies = select(Company.id).where(Company.id == acc.company_id)
    out = set()
    for other in db.scalars(select(MailAccount).where(MailAccount.id != (acc.id or 0),
                                                      MailAccount.imap_host == acc.imap_host,
                                                      MailAccount.company_id.in_(companies))):
        a = alias_address(other)
        if a and (other.username or "").strip().lower() == login:
            out.add(a)
    return out


def belongs_to(db: Session, acc: MailAccount, msg, direction: str, aliases: set[str] | None = None) -> bool:
    """Czy wiadomosc z tego konta pokazujemy w tej skrzynce (rozdzielenie aliasu od skrzynki glownej)."""
    alias = alias_address(acc)
    frm = {a.lower() for _, a in addresses(_hdr(msg, "From"))}
    if alias:
        if direction == "out":
            return alias in frm
        return alias in _header_addrs(msg, RECIPIENT_HEADERS)
    aliases = sibling_aliases(db, acc) if aliases is None else aliases
    if not aliases:
        return True
    if direction == "out":
        return not (frm & aliases)
    own = (acc.email or "").strip().lower()
    if not (_header_addrs(msg, RECIPIENT_HEADERS) & aliases):
        return True
    return own in _header_addrs(msg, ("To", "Cc"))


def block_pattern(value: str) -> str:
    """Adres (jan@x.pl) albo cala domena (@x.pl) do listy blokad; pusty napis, gdy niepoprawny."""
    v = (value or "").strip().lower()
    if re.fullmatch(r"[^@\s<>]+@[^@\s<>]+\.[^@\s<>]+", v) or re.fullmatch(r"@[^@\s<>]+\.[^@\s<>]+", v):
        return v[:200]
    if re.fullmatch(r"[^@\s<>]+\.[^@\s<>]+", v):
        return "@" + v[:199]
    return ""


def is_blocked(db: Session, company_id: int, addr: str) -> bool:
    a = (addr or "").strip().lower()
    if "@" not in a:
        return False
    pats = {a, "@" + a.split("@", 1)[1]}
    return db.scalar(select(MailBlock.id).where(MailBlock.company_id == company_id, MailBlock.pattern.in_(pats))
                     .limit(1)) is not None


def report_spam(db: Session, m: MailMessage) -> str:
    """Przenosi wiadomosc do folderu spamu na serwerze (Gmail uczy sie filtra); w Sygnavo trafia do folderu Spam."""
    acc = m.account
    note = ""
    if m.direction == "in" and m.uid and m.folder:
        try:
            im = connect_imap(acc)
            try:
                target = spam_folder(im)
                if not target:
                    note = "Na serwerze nie znalazłem folderu spamu; przeniosłem tylko w Sygnavo."
                else:
                    typ, _ = im.select(_quote(m.folder))
                    if typ != "OK":
                        raise MailError(f"nie mogę otworzyć folderu {m.folder}")
                    typ, _ = im.uid("MOVE", str(m.uid), _quote(target))
                    if typ != "OK":
                        typ, _ = im.uid("COPY", str(m.uid), _quote(target))
                        if typ == "OK":
                            im.uid("STORE", str(m.uid), "+FLAGS", "(\\Deleted)")
                    note = f"Przeniesiono do folderu {target} na serwerze." if typ == "OK" else \
                        "Serwer nie przyjął przeniesienia do spamu; przeniosłem tylko w Sygnavo."
            finally:
                try:
                    im.logout()
                except Exception:  # noqa: BLE001
                    pass
        except (MailError, imaplib.IMAP4.error, OSError) as e:
            note = f"Nie udało się połączyć z serwerem ({e}); przeniosłem tylko w Sygnavo."
    m.box = "spam"
    m.seen = True
    return note


TRASH_NAMES = ("[Gmail]/Kosz", "[Gmail]/Trash", "[Gmail]/Bin", "Trash", "Kosz", "INBOX.Trash", "Deleted Items",
               "Deleted Messages", "Elementy usunięte")


def trash_folder(m) -> str | None:
    return _special_folder(m, "\\trash", TRASH_NAMES)


def _expunge_uids(im, uids: str) -> None:
    """Kasuje z folderu tylko NASZE wiadomosci oznaczone \\Deleted. Zwykly EXPUNGE usunalby tez cudze
    (oznaczone w innym programie), wiec bez UIDPLUS robimy go tylko, gdy innych \\Deleted w folderze nie ma."""
    caps = {str(c).upper() for c in (getattr(im, "capabilities", None) or ())}
    if "UIDPLUS" in caps:
        im.uid("EXPUNGE", uids)
        return
    typ, data = im.uid("SEARCH", None, "DELETED")
    flagged = {int(x) for x in (data[0].split() if typ == "OK" and data and data[0] else [])}
    if flagged and flagged <= {int(x) for x in uids.split(",")}:
        im.expunge()


def _on_server(m: MailMessage) -> bool:
    return bool(m.folder and m.folder != "firmao" and m.account is not None and m.account.active
                and m.account.imap_host)


def _uids_by_msgid(im, msgid: str) -> list[int]:
    if not msgid:
        return []
    typ, data = im.uid("SEARCH", None, "HEADER", "Message-ID", '"' + msgid.replace('"', '') + '"')
    if typ != "OK" or not data or not data[0]:
        return []
    return [int(x) for x in data[0].split()]


def _with_imap(acc: MailAccount, fn) -> str:
    """Wykonuje fn(im) na jednym polaczeniu ze skrzynka. Zwraca opis bledu albo pusty tekst."""
    try:
        im = connect_imap(acc)
    except (MailError, imaplib.IMAP4.error, OSError) as e:
        return f"{acc.email}: brak połączenia z serwerem ({e})"
    try:
        fn(im)
        return ""
    except (imaplib.IMAP4.error, OSError) as e:
        return f"{acc.email}: {e}"
    finally:
        try:
            im.logout()
        except Exception:  # noqa: BLE001
            pass


def _group(msgs: list[MailMessage]) -> dict[int, list[MailMessage]]:
    out: dict[int, list[MailMessage]] = {}
    for m in msgs:
        out.setdefault(m.account_id, []).append(m)
    return out


def move_to_trash(db: Session, msgs: list[MailMessage]) -> list[str]:
    """Usun: wiadomosc trafia do Kosza w Sygnavo i do kosza na serwerze poczty (jak "Usun" w Gmailu).
    Folder zrodlowy zostaje w m.folder, zeby "Przywroc" odlozyl ja na miejsce. Zwraca opisy bledow."""
    errors: list[str] = []
    for msgs_acc in _group([m for m in msgs if m.box != "kosz"]).values():
        acc = msgs_acc[0].account
        remote = [m for m in msgs_acc if _on_server(m) and m.uid]

        def work(im, remote=remote):
            target = trash_folder(im)
            if not target:
                raise imaplib.IMAP4.error("na serwerze nie ma folderu kosza")
            by_folder: dict[str, list[MailMessage]] = {}
            for m in remote:
                by_folder.setdefault(m.folder, []).append(m)
            for folder, part in by_folder.items():
                if folder == target:
                    continue
                typ, _ = im.select(_quote(folder))
                if typ != "OK":
                    continue  # folderu juz nie ma: wiadomosci na serwerze tez nie
                uids = ",".join(str(m.uid) for m in part)
                typ, _ = im.uid("MOVE", uids, _quote(target))
                if typ != "OK":
                    typ, _ = im.uid("COPY", uids, _quote(target))
                    if typ != "OK":
                        raise imaplib.IMAP4.error(f"serwer nie przyjął przeniesienia do kosza ({folder})")
                    im.uid("STORE", uids, "+FLAGS", "(\\Deleted)")
                    _expunge_uids(im, uids)

        err = _with_imap(acc, work) if remote else ""
        if err:
            errors.append(err)
            continue  # nic nie zmieniamy w Sygnavo, gdy serwer nie przyjal: stan zgodny ze skrzynka
        for m in msgs_acc:
            m.box = "kosz"
            if m.direction == "in" and not m.seen:
                m.seen = True
            m.seen_push = False
            if _on_server(m):
                m.uid = None  # w koszu na serwerze UID jest inny; Przywroc szuka po Message-ID
    return errors


def restore_from_trash(db: Session, msgs: list[MailMessage]) -> list[str]:
    """Przywroc z Kosza: w Sygnavo wraca do swojego folderu, na serwerze z kosza do folderu zrodlowego."""
    errors: list[str] = []
    for msgs_acc in _group([m for m in msgs if m.box == "kosz"]).values():
        acc = msgs_acc[0].account
        remote = [m for m in msgs_acc if _on_server(m) and m.message_id]
        found: dict[int, int] = {}

        def work(im, remote=remote):
            target = trash_folder(im)
            if not target:
                return
            for m in remote:
                typ, _ = im.select(_quote(target))
                if typ != "OK":
                    return
                uids = _uids_by_msgid(im, m.message_id)
                if not uids:
                    continue  # serwer juz oproznil kosz: zostaje tylko kopia w Sygnavo
                uidset = ",".join(str(u) for u in uids)
                typ, _ = im.uid("MOVE", uidset, _quote(m.folder))
                if typ != "OK":
                    typ, _ = im.uid("COPY", uidset, _quote(m.folder))
                    if typ != "OK":
                        raise imaplib.IMAP4.error(f"serwer nie przyjął przywrócenia do {m.folder}")
                    im.uid("STORE", uidset, "+FLAGS", "(\\Deleted)")
                    _expunge_uids(im, uidset)
                typ, _ = im.select(_quote(m.folder), readonly=True)
                if typ == "OK":
                    back = _uids_by_msgid(im, m.message_id)
                    if back:
                        found[m.id] = back[-1]

        err = _with_imap(acc, work) if remote else ""
        if err:
            errors.append(err)
            continue
        for m in msgs_acc:
            m.box = ""
            if m.id in found:
                m.uid = found[m.id]
    return errors


def delete_forever(db: Session, msgs: list[MailMessage]) -> list[str]:
    """Usun na zawsze (tylko z Kosza): kasuje z Sygnavo i z kosza na serwerze poczty. Nieodwracalne."""
    errors: list[str] = []
    for msgs_acc in _group([m for m in msgs if m.box == "kosz"]).values():
        acc = msgs_acc[0].account
        remote = [m for m in msgs_acc if _on_server(m) and m.message_id]

        def work(im, remote=remote):
            target = trash_folder(im)
            if not target:
                return
            typ, _ = im.select(_quote(target))
            if typ != "OK":
                return
            uids = [u for m in remote for u in _uids_by_msgid(im, m.message_id)]
            if uids:
                uidset = ",".join(str(u) for u in uids)
                im.uid("STORE", uidset, "+FLAGS", "(\\Deleted)")
                _expunge_uids(im, uidset)

        err = _with_imap(acc, work) if remote else ""
        if err:
            errors.append(err)
            continue
        for m in msgs_acc:
            db.delete(m)
    return errors


def mark_unseen(db: Session, msgs: list[MailMessage]) -> list[str]:
    """Oznacz jako nieprzeczytane, takze na serwerze (inaczej pobranie poczty od razu oznaczy je z powrotem)."""
    errors: list[str] = []
    for msgs_acc in _group([m for m in msgs if m.direction == "in" and m.seen]).values():
        acc = msgs_acc[0].account
        remote = [m for m in msgs_acc if _on_server(m) and m.uid and m.box != "kosz"]

        def work(im, remote=remote):
            by_folder: dict[str, list[MailMessage]] = {}
            for m in remote:
                by_folder.setdefault(m.folder, []).append(m)
            for folder, part in by_folder.items():
                typ, _ = im.select(_quote(folder))
                if typ == "OK":
                    im.uid("STORE", ",".join(str(m.uid) for m in part), "-FLAGS", "(\\Seen)")

        err = _with_imap(acc, work) if remote else ""
        if err:
            errors.append(err)
            continue
        for m in msgs_acc:
            m.seen = False
            m.seen_push = False
    return errors


_QUOTE_LINK = re.compile(r"\s*<(?:https?://|mailto:)[^>\s]*>")
_QUOTE_IMG = re.compile(r"\[(?:X|image:[^\]]*|cid:[^\]]*)\]", re.I)


def quote_text(text: str, limit: int = 200) -> str:
    """Cytat oryginalu w odpowiedzi: bez dopisanych adresow linkow "<https://...>" i "<mailto:...>",
    bez zaslepek obrazkow "[X]", "[image: ...]", najwyzej jedna pusta linia z rzedu, bez pustych na koncu."""
    out: list[str] = []
    for line in (text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if line.lstrip().startswith(">"):
            line = line.rstrip()  # starszy cytat zostawiamy, tylko bez spacji na koncu
        else:
            line = _QUOTE_IMG.sub("", _QUOTE_LINK.sub("", line)).replace("\u00a0", " ").rstrip()
        if not line.strip():
            if out and out[-1] != "":
                out.append("")
            continue
        out.append(line)
        if len(out) >= limit:
            break
    while out and out[-1] == "":
        out.pop()
    return "\n".join("> " + x if x else ">" for x in out)


_Q_DROP = re.compile(r"<(script|style|head|title|xml)\b.*?</\1\s*>|<!--.*?-->|<(?:meta|link|base)\b[^>]*>", re.I | re.S)
_Q_BODY = re.compile(r"<body\b[^>]*>(.*)</body\s*>", re.I | re.S)
_Q_WRAP = re.compile(r"</?(?:html|body|!doctype)\b[^>]*>", re.I)
_Q_CIDIMG = re.compile(r"<img\b[^>]*\bsrc\s*=\s*[\"']?cid:[^>]*>", re.I)
_Q_ON = re.compile(r"\s+on[a-z]+\s*=\s*(\"[^\"]*\"|'[^']*'|[^\s>]+)", re.I)
_Q_JS = re.compile(r"(href|src)\s*=\s*([\"']?)\s*javascript:", re.I)


def clean_html(raw: str) -> str:
    """HTML wpisany w edytorze (szablon, tresc maila): bez skryptow, <head>, zdarzen on*, linkow javascript:.
    Style w atrybutach, obrazki z adresow https i tabelki (stopka) zostaja."""
    raw = raw or ""
    b = _Q_BODY.search(raw)
    raw = b.group(1) if b else raw
    raw = re.sub(r"<(script|head|title|xml|iframe|object|embed)\b.*?</\1\s*>|<!--.*?-->|<(?:meta|link|base|iframe|object|embed|form|input)\b[^>]*>",
                 "", raw, flags=re.I | re.S)
    raw = _Q_WRAP.sub("", raw)
    return _Q_JS.sub(r"\1=\2#", _Q_ON.sub("", raw)).strip()


def _quote_html_body(m: MailMessage, keep_cid: bool = False) -> str:
    """Tresc oryginalu do <blockquote> w czesci HTML odpowiedzi (jak Gmail): formatowanie zostaje,
    bez <head>, stylow globalnych, skryptow i obrazkow cid: (ich zalacznikow nie wysylamy ponownie).
    keep_cid=True (przekazanie dalej): obrazki cid: zostaja, ich pliki ida razem z mailem (forward_quote)."""
    raw = m.body_html or ""
    if raw.strip():
        b = _Q_BODY.search(raw)
        raw = b.group(1) if b else raw
        raw = _Q_DROP.sub("", raw) if keep_cid else _Q_CIDIMG.sub("", _Q_DROP.sub("", raw))
        raw = _Q_WRAP.sub("", raw)
        raw = _Q_JS.sub(r"\1=\2#", _Q_ON.sub("", raw))
        if raw.strip():
            return raw.strip()
    return html.escape(m.body_text or "").replace("\n", "<br>\n")


def reply_quote(m: MailMessage) -> dict:
    """Cytat do odpowiedzi: naglowek "W dniu ... napisal(a):", wersja tekstowa ("> ") i HTML (blockquote)."""
    when = m.date.strftime("%d.%m.%Y %H:%M") if m.date else ""
    who = f"{m.from_name} <{m.from_addr}>" if m.from_name and m.from_addr else (m.from_addr or m.from_name or "")
    plain = m.body_text or html_to_text(m.body_html or "")
    return {"header": f"W dniu {when} {who} napisał(a):", "text": quote_text(plain), "html": _quote_html_body(m),
            "preview": "\n".join(x[2:] if x.startswith("> ") else x[1:] for x in quote_text(plain, limit=60).split("\n"))}


FWD_LINE = "---------- Przekazana wiadomość ----------"


def forward_quote(m: MailMessage) -> dict:
    """Przekazanie dalej (jak w Gmailu): naglowek z Od / Data / Temat / Do / DW i cala tresc oryginalu bez "> ".
    W HTML formatowanie oryginalu zostaje, razem z obrazkami osadzonymi w tresci (cid:), ktore ida jako czesci maila."""
    when = m.date.strftime("%d.%m.%Y %H:%M") if m.date else ""
    who = f"{m.from_name} <{m.from_addr}>" if m.from_name and m.from_addr else (m.from_addr or m.from_name or "")
    lines = [FWD_LINE, f"Od: {who}", f"Data: {when}", f"Temat: {m.subject or ''}", f"Do: {m.to_addrs or ''}"]
    if m.cc_addrs:
        lines.append(f"DW: {m.cc_addrs}")
    plain = (m.body_text or html_to_text(m.body_html or "")).replace("\r\n", "\n").replace("\r", "\n").strip()
    html_body = _quote_html_body(m, keep_cid=True)
    inline = []
    for a in m.attachments:
        if a.inline and a.content_id and a.stored and f"cid:{a.content_id}".lower() in html_body.lower():
            inline.append((a.content_id, a.content_type or "image/png", a.data))
    preview = "\n".join(plain.split("\n")[:60])
    return {"fwd": True, "header": "\n".join(lines), "text": plain, "html": html_body, "inline": inline,
            "preview": preview}


QUOTE_STYLE = "margin:0 0 0 .8ex;border-left:1px solid #ccc;padding-left:1ex"


def _subject_key(s: str) -> str:
    return " ".join((s or "").split()).lower()


def _firmao_twin(db: Session, acc: MailAccount, direction: str, sender: str, subject: str,
                 date: dt.datetime | None) -> MailMessage | None:
    """Mail przeniesiony z Firmao (folder "firmao", app/firmao_mails.py) o tym samym nadawcy, temacie i czasie.
    Temat porownujemy bez wielkosci liter i nadmiarowych spacji (Firmao i naglowek IMAP roznia sie zawijaniem)."""
    if date is None:
        return None
    window = dt.timedelta(minutes=3)
    key = _subject_key(subject)
    for m in db.scalars(select(MailMessage).where(
            MailMessage.account_id == acc.id, MailMessage.folder == "firmao", MailMessage.message_id == "",
            MailMessage.direction == direction, MailMessage.from_addr == sender,
            MailMessage.date.between(date - window, date + window)).order_by(MailMessage.id)):
        if _subject_key(m.subject) == key:
            return m
    return None


def quota_keep(db: Session, acc: MailAccount) -> bool:
    """Czy zapisywac zalaczniki nowych maili (False, gdy organizacja przekroczyla limit miejsca)."""
    from .. import quota
    return quota.mail_keep_attachments(db, acc.company_id)


def store(db: Session, acc: MailAccount, raw: bytes, folder: str, uid: int | None, direction: str,
          seen: bool = False, aliases: set[str] | None = None, keep_data: bool = True) -> MailMessage | None:
    msg, text, html_body, atts, date = _parse(raw)
    if not belongs_to(db, acc, msg, direction, aliases):
        return None
    if direction == "in":
        frm0 = addresses(_hdr(msg, "From"))
        if frm0 and is_blocked(db, acc.company_id, frm0[0][1]):
            return None
    msgid = _hdr(msg, "Message-ID").strip()[:300]
    if msgid and db.scalar(select(MailMessage.id).where(MailMessage.account_id == acc.id,
                                                       MailMessage.message_id == msgid,
                                                       MailMessage.direction == direction)):
        return None
    frm = addresses(_hdr(msg, "From"))
    to = _hdr(msg, "To")
    cc = _hdr(msg, "Cc")
    subject = _hdr(msg, "Subject")[:500]
    twin = _firmao_twin(db, acc, direction, frm[0][1] if frm else "", subject, date)
    if twin is not None:
        # Ta sama wiadomosc jest juz z historii Firmao: uzupelnij ja (tresc, zalaczniki), zamiast dublowac.
        twin.message_id = msgid
        twin.in_reply_to = _hdr(msg, "In-Reply-To").strip()[:300]
        twin.to_addrs, twin.cc_addrs = to or twin.to_addrs, cc or twin.cc_addrs
        if text:
            twin.body_text = text
        if html_body:
            twin.body_html = html_body
        if not twin.attachments:
            for name, ctype, size, data, cid in atts:
                inl = _inline(cid, html_body)
                twin.attachments.append(MailAttachment(filename=name[:300], content_type=ctype[:100], size=size,
                                                       data=data if keep_data or inl else None, content_id=cid,
                                                       inline=inl))
        return twin
    if direction == "in":
        people = [a for _, a in frm]
    else:
        people = [a for _, a in addresses(to) + addresses(cc)]
    m = MailMessage(
        account_id=acc.id, direction=direction, folder=folder, uid=uid, message_id=msgid,
        in_reply_to=_hdr(msg, "In-Reply-To").strip()[:300], subject=subject,
        from_addr=frm[0][1] if frm else "", from_name=(frm[0][0] if frm else "")[:200], to_addrs=to, cc_addrs=cc,
        date=date or _utcnow(), body_text=text or "", body_html=html_body or "", seen=seen or direction == "out",
    )
    c = contractor_for(db, people, acc.company_id)
    m.contractor_id = c.id if c else None
    # Wyslane przez nas: numer naszej faktury w temacie wystarcza (np. kopia do ksiegowej); odebrane: tylko od nabywcy.
    inv = invoice_for(db, acc.company_id, subject, m.contractor_id if direction == "in" else None)
    m.invoice_id = inv.id if inv else None
    for name, ctype, size, data, cid in atts:
        inl = _inline(cid, html_body)
        # Obrazki w tresci (kody QR, logo) zapisujemy zawsze, bo bez nich mail nie wyglada jak w oryginale.
        m.attachments.append(MailAttachment(filename=name[:300], content_type=ctype[:100], size=size,
                                            data=data if keep_data or inl else None, content_id=cid, inline=inl))
    db.add(m)
    if direction == "out":
        # Status doreczenia: swieze wyslane (z Sygnavo albo z telefonu); historii sprzed funkcji nie oceniamy.
        m.dsn_track = m.date is not None and m.date >= dsn.now_local() - dt.timedelta(days=1)
    elif direction == "in":
        dsn.handle_incoming(db, acc, raw, m)
    return m


def _sync_folder(db: Session, acc: MailAccount, m, folder: str, direction: str, state: dict) -> int:
    typ, _ = m.select(_quote(folder), readonly=True)
    if typ != "OK":
        return 0
    _, data = m.response("UIDVALIDITY")
    v = data[0] if data else None
    validity = v.decode() if isinstance(v, bytes) else str(v or "")
    st = state.get(folder) or {}
    if validity and st.get("validity") and st.get("validity") != validity:
        st = {}
    last = int(st.get("last") or 0)
    if last:
        typ, data = m.uid("SEARCH", None, f"UID {last + 1}:*")
    else:
        since = (clock.today_local() - dt.timedelta(days=FIRST_SYNC_DAYS)).strftime("%d-%b-%Y")
        typ, data = m.uid("SEARCH", None, f"SINCE {since}")
    uids = sorted(int(x) for x in (data[0].split() if typ == "OK" and data and data[0] else []))
    uids = [u for u in uids if u > last]
    if not last:
        uids = uids[-FIRST_SYNC_MAX:]
    uids = uids[:BATCH_MAX]
    count = 0
    aliases = sibling_aliases(db, acc)
    for uid in uids:
        typ, data = m.uid("FETCH", str(uid), "(FLAGS BODY.PEEK[])")
        if typ != "OK" or not data:
            continue
        raw = flags = None
        for item in data:
            if isinstance(item, tuple) and len(item) >= 2:
                flags, raw = item[0], item[1]
                break
        if raw is None:
            continue
        seen = b"\\Seen" in (flags or b"")
        keep = quota_keep(db, acc)
        if store(db, acc, raw, folder, uid, direction, seen=seen, aliases=aliases, keep_data=keep) is not None:
            count += 1
        last = max(last, uid)
    if not uids and not last:
        # pusta skrzynka przy pierwszym pobraniu: zapamietaj, zeby nastepnym razem nie szukac po dacie
        typ, data = m.uid("SEARCH", None, "ALL")
        all_uids = [int(x) for x in (data[0].split() if typ == "OK" and data and data[0] else [])]
        last = max(all_uids) if all_uids else 0
    state[folder] = {"validity": validity, "last": last}
    return count


def sync_account(db: Session, acc: MailAccount) -> int:
    """Pobiera nowe wiadomosci. Zwraca liczbe nowych. Bledy zapisuje w acc.last_error."""
    total = 0
    try:
        m = connect_imap(acc)
        try:
            state = _state(acc)
            total += _sync_folder(db, acc, m, "INBOX", "in", state)
            sent = sent_folder(m)
            if sent:
                total += _sync_folder(db, acc, m, sent, "out", state)
            total += _backfill(db, acc, m, sent, state)
            acc.sync_state = json.dumps(state)
            db.flush()
            push_seen(db, acc, m)
            pull_seen(db, acc, m)
            try:
                with db.begin_nested():
                    dsn.rescan(db, acc)
            except Exception:  # noqa: BLE001  (status zwrotow nie moze zatrzymac pobierania poczty)
                pass
        finally:
            try:
                m.logout()
            except Exception:  # noqa: BLE001
                pass
        acc.last_error = ""
    except (MailError, imaplib.IMAP4.error, OSError, ValueError) as e:
        acc.last_error = str(e)[:500]
    acc.last_sync = _utcnow()
    return total


def mark_seen(m: MailMessage) -> None:
    """Przeczytany w Sygnavo. Mail z serwera poczty (ma folder IMAP i UID) czeka na oznaczenie \\Seen
    w skrzynce; zrobi to zadanie poczty przy najblizszym pobraniu (push_seen), bez czekania w zapytaniu."""
    if m.seen:
        return
    m.seen = True
    if m.direction == "in" and m.uid and m.folder and m.folder != "firmao" and m.account.active:
        m.seen_push = True


def push_seen(db: Session, acc: MailAccount, im) -> int:
    """Ustawia \\Seen na serwerze dla maili przeczytanych w Sygnavo. Zwraca liczbe oznaczonych."""
    pending = list(db.scalars(select(MailMessage).where(MailMessage.account_id == acc.id,
                                                       MailMessage.seen_push.is_(True))))
    done = 0
    by_folder: dict[str, list[MailMessage]] = {}
    for m in pending:
        by_folder.setdefault(m.folder, []).append(m)
    for folder, msgs in by_folder.items():
        typ, _ = im.select(_quote(folder))
        if typ != "OK":
            continue  # folderu juz nie ma na serwerze: sprobujemy przy nastepnym pobraniu
        for i in range(0, len(msgs), 200):
            part = msgs[i:i + 200]
            typ, _ = im.uid("STORE", ",".join(str(m.uid) for m in part), "+FLAGS", "(\\Seen)")
            if typ == "OK":
                for m in part:
                    m.seen_push = False
                done += len(part)
    return done


def pull_seen(db: Session, acc: MailAccount, im, folder: str = "INBOX") -> int:
    """Stan "przeczytany" ze skrzynki na serwerze: nieprzeczytany w Sygnavo zostaje tylko mail, ktory jest
    nieprzeczytany w Odebranych (INBOX) na serwerze, tak jak licznik w Gmailu czy na telefonie. Mail przeczytany
    w innym programie, przeniesiony z Odebranych (np. zarchiwizowany w Gmailu) albo pobrany z folderu
    "Wszystkie" przy dociaganiu historii, a w Odebranych nieobecny, staje sie przeczytany. Maile z folderu
    innego niz INBOX porownujemy po Message-ID (UID jest inny w kazdym folderze). Tylko w jedna strone:
    przeczytanego w Sygnavo nie cofamy na nieprzeczytany."""
    unread = list(db.scalars(select(MailMessage).where(
        MailMessage.account_id == acc.id, MailMessage.direction == "in", MailMessage.seen.is_(False),
        MailMessage.uid.is_not(None), MailMessage.folder != "firmao")))
    if not unread:
        return 0
    typ, _ = im.select(_quote(folder), readonly=True)
    if typ != "OK":
        return 0
    typ, data = im.uid("SEARCH", None, "UNSEEN")
    if typ != "OK":
        return 0
    server_unseen = sorted({int(x) for x in (data[0].split() if data and data[0] else [])})
    unseen_ids: set[str] = set()
    if server_unseen and any(m.folder != folder for m in unread):
        for i in range(0, len(server_unseen), 200):
            part = ",".join(str(u) for u in server_unseen[i:i + 200])
            typ, data = im.uid("FETCH", part, "(BODY.PEEK[HEADER.FIELDS (MESSAGE-ID)])")
            if typ != "OK":
                return 0  # nie wiemy, ktore sa nieprzeczytane: nic nie zmieniamy
            for item in data or []:
                if isinstance(item, tuple) and len(item) >= 2 and item[1]:
                    hdr = email.message_from_bytes(item[1], policy=email.policy.default)
                    mid = _hdr(hdr, "Message-ID").strip()[:300]
                    if mid:
                        unseen_ids.add(mid)
    in_inbox = set(server_unseen)
    n = 0
    for m in unread:
        still = m.uid in in_inbox if m.folder == folder else bool(m.message_id) and m.message_id in unseen_ids
        if not still:
            m.seen = True
            n += 1
    return n


def _own_addresses(db: Session, acc: MailAccount) -> set[str]:
    own = {(acc.email or "").strip().lower(), (acc.username or "").strip().lower()} - {""}
    return own | sibling_aliases(db, acc)


def _backfill(db: Session, acc: MailAccount, m, sent: str | None, state: dict) -> int:
    """Dociaga paczke starszych maili (od najnowszych do najstarszych). Stan w state["_hist"]."""
    hist = state.get("_hist") or {}
    if hist.get("done"):
        return 0
    allf = all_folder(m)
    folders = [(allf, None)] if allf else [("INBOX", "in")] + ([(sent, "out")] if sent else [])
    own = _own_addresses(db, acc)
    aliases = sibling_aliases(db, acc)
    budget, count, done = BACKFILL_BATCH, 0, True
    for folder, direction in folders:
        fst = hist.get(folder) or {}
        if fst.get("done"):
            continue
        if budget <= 0:
            done = False
            continue
        typ, _ = m.select(_quote(folder), readonly=True)
        if typ != "OK":
            fst["done"] = True
            hist[folder] = fst
            continue
        _, data = m.response("UIDVALIDITY")
        v = data[0] if data else None
        validity = v.decode() if isinstance(v, bytes) else str(v or "")
        if fst.get("validity") and validity and fst["validity"] != validity:
            fst = {}
        first = fst.get("first")
        if first is None:
            # start: od najstarszego juz pobranego w tym folderze, a dla folderu "wszystkie" od jego konca
            if direction is not None:
                low = db.scalar(select(MailMessage.uid).where(MailMessage.account_id == acc.id,
                                                              MailMessage.folder == folder,
                                                              MailMessage.uid.is_not(None))
                                .order_by(MailMessage.uid.asc()).limit(1))
                first = low if low is not None else int((state.get(folder) or {}).get("last") or 0) + 1
            else:
                typ, data = m.uid("SEARCH", None, "ALL")
                ids = [int(x) for x in (data[0].split() if typ == "OK" and data and data[0] else [])]
                first = (max(ids) + 1) if ids else 1
        uids = []
        if first > 1:
            typ, data = m.uid("SEARCH", None, f"UID 1:{first - 1}")
            uids = sorted((int(x) for x in (data[0].split() if typ == "OK" and data and data[0] else [])
                           if int(x) < first), reverse=True)
        batch = uids[:budget]
        for uid in batch:
            typ, data = m.uid("FETCH", str(uid), "(FLAGS BODY.PEEK[])")
            first = uid
            raw = flags = None
            for item in data or []:
                if isinstance(item, tuple) and len(item) >= 2:
                    flags, raw = item[0], item[1]
                    break
            if typ != "OK" or raw is None or b"\\Draft" in (flags or b""):
                continue
            d = direction
            if d is None:
                msg = email.message_from_bytes(raw, policy=email.policy.default)
                frm = {a for _, a in addresses(_hdr(msg, "From"))}
                d = "out" if frm & own else "in"
            seen = b"\\Seen" in (flags or b"")
            if store(db, acc, raw, folder, uid, d, seen=seen, aliases=aliases, keep_data=False) is not None:
                count += 1
        budget -= len(batch)
        fst.update(validity=validity, first=first)
        if len(batch) == len(uids):
            fst["done"] = True
        else:
            done = False
        hist[folder] = fst
    hist["done"] = done and all((hist.get(f) or {}).get("done") for f, _ in folders)
    state["_hist"] = hist
    return count


def history_status(acc: MailAccount) -> str:
    hist = _state(acc).get("_hist") or {}
    if hist.get("done"):
        return "done"
    return "running" if hist else "waiting"


def _fetch_raw(db: Session, msg: MailMessage) -> bytes | None:
    """Caly mail z serwera IMAP (tylko odczyt, bez zmiany flag). None, gdy skrzynka nie ma IMAP (np. archiwum Firmao)."""
    acc = db.get(MailAccount, msg.account_id) if msg else None
    if acc is None or not acc.imap_host or not msg.uid or not msg.folder or msg.folder == "firmao":
        return None
    m = connect_imap(acc)
    try:
        typ, _ = m.select(_quote(msg.folder), readonly=True)
        if typ != "OK":
            return None
        typ, data = m.uid("FETCH", str(msg.uid), "(BODY.PEEK[])")
        raw = next((it[1] for it in data or [] if isinstance(it, tuple) and len(it) >= 2), None)
    finally:
        try:
            m.logout()
        except Exception:  # noqa: BLE001
            pass
    if typ != "OK" or raw is None:
        return None
    return raw


def _same_part(parsed: list, msg: MailMessage, att: MailAttachment):
    """Czesc maila z serwera odpowiadajaca zapisanemu zalacznikowi: ta sama nazwa pliku, ta sama kolejnosc."""
    same = [p for p in parsed if p[0][:300] == att.filename]
    mine = [a for a in sorted(msg.attachments, key=lambda a: a.id) if a.filename == att.filename]
    k = mine.index(att) if att in mine else -1
    return same[k] if 0 <= k < len(same) else None


def fetch_attachment(db: Session, att: MailAttachment) -> bytes | None:
    """Tresc zalacznika, ktorego nie zapisalismy (stary mail): pobiera mail z serwera i zapisuje zalacznik."""
    msg = att.message
    raw = _fetch_raw(db, msg)
    if raw is None:
        return None
    p = _same_part(_parse(raw)[3], msg, att)
    if p is None or p[3] is None:
        return None
    from .. import quota
    if not quota.mail_keep_attachments(db, acc_company(msg)):
        return p[3]  # organizacja ponad limitem miejsca: tylko podajemy plik, nie zapisujemy
    att.data = p[3]
    db.commit()
    return att.data


def acc_company(msg: MailMessage) -> int:
    return msg.account.company_id


def needs_inline(msg: MailMessage) -> bool:
    """Tresc HTML odwoluje sie do obrazkow cid:, ktorych nie mamy (mail pobrany przed obsluga obrazkow osadzonych)."""
    html_body = (msg.body_html or "").lower()
    if "cid:" not in html_body:
        return False
    have = {a.content_id.lower() for a in msg.attachments if a.content_id and a.stored}
    refs = set(re.findall(r"cid:([^\s\"'>)]+)", html_body))
    return bool(refs - have)


def ensure_inline(db: Session, msg: MailMessage) -> bool:
    """Uzupelnia obrazki osadzone (cid:) starego maila: jednorazowo czyta mail z serwera IMAP (tylko odczyt)."""
    raw = _fetch_raw(db, msg)
    if raw is None:
        return False
    _, _, html_body, parsed, _ = _parse(raw)
    changed = False
    for p in parsed:
        name, ctype, size, data, cid = p
        if not cid:
            continue
        att = next((a for a in msg.attachments if a.content_id == cid), None)
        if att is None:
            att = next((a for a in msg.attachments if not a.content_id and _same_part(parsed, msg, a) is p), None)
        if att is None:
            att = MailAttachment(filename=name[:300], content_type=ctype[:100], size=size)
            msg.attachments.append(att)
        att.content_id = cid
        att.inline = _inline(cid, msg.body_html or html_body)
        if not att.stored:
            att.data = data
        changed = True
    if changed:
        db.commit()
    return changed


def sync_all(db: Session) -> int:
    n = 0
    for acc in db.scalars(select(MailAccount).where(MailAccount.active.is_(True))):
        n += sync_account(db, acc)
        db.commit()
    return n


# ------------------------------------------------------------------ SMTP

def connect_smtp(acc: MailAccount):
    if config.TEST_PANEL:
        raise MailError(config.TEST_PANEL_MSG)
    if smtp_factory is not None:
        return smtp_factory(acc)
    ctx = ssl.create_default_context()
    try:
        if acc.smtp_security == "starttls":
            s = smtplib.SMTP(acc.smtp_host, acc.smtp_port or 587, timeout=30)
            s.starttls(context=ctx)
        else:
            s = smtplib.SMTP_SSL(acc.smtp_host, acc.smtp_port or 465, context=ctx, timeout=30)
        s.login(acc.username or acc.email, _password(acc))
        return s
    except (smtplib.SMTPException, OSError) as e:
        raise MailError(f"SMTP {acc.smtp_host}: {e}") from e


def _valid_list(value: str) -> list[str]:
    out = []
    for part in re.split(r"[,;]", value or ""):
        part = part.strip()
        if not part:
            continue
        _, addr = email.utils.parseaddr(part)
        if not re.fullmatch(r"[^@\s<>]+@[^@\s<>]+\.[^@\s<>]+", addr or ""):
            raise MailError(f"Niepoprawny adres: {part}")
        out.append(part)
    return out


MAX_INLINE_IMAGE = 10 * 1024 * 1024
MAX_INLINE_TOTAL = 20 * 1024 * 1024
_DATA_IMG = re.compile(r"(<img\b[^>]*?\bsrc\s*=\s*)([\"'])data:(image/(?:png|jpe?g|gif|webp));base64,([A-Za-z0-9+/=\s]+)\2",
                       re.I)
_DATA_IMG_OTHER = re.compile(r"<img\b[^>]*?\bsrc\s*=\s*[\"']?data:[^>]*>", re.I)


def embed_images(body_html: str, domain: str) -> tuple[str, list[tuple[str, str, bytes]]]:
    """Obrazki wstawione w tresc (wklejony zrzut ekranu, plik z dysku: <img src="data:...">) jako czesci maila cid:,
    tak jak robi to Gmail; data: w tresci wiekszosc programow pocztowych blokuje. Zwraca (HTML, [(cid, typ, dane)])."""
    import base64
    import binascii
    parts: list[tuple[str, str, bytes]] = []

    def rep(m):
        try:
            data = base64.b64decode(re.sub(r"\s+", "", m.group(4)), validate=True)
        except (binascii.Error, ValueError):
            raise MailError("Obrazek w treści jest uszkodzony. Wstaw go jeszcze raz.") from None
        if len(data) > MAX_INLINE_IMAGE:
            raise MailError("Obrazek w treści jest za duży (ponad 10 MB). Wstaw mniejszy albo dodaj go jako załącznik.")
        ctype = m.group(3).lower().replace("image/jpg", "image/jpeg")
        cid = email.utils.make_msgid(domain=domain)[1:-1]
        parts.append((cid, ctype, data))
        return f"{m.group(1)}{m.group(2)}cid:{cid}{m.group(2)}"

    if "data:" not in (body_html or ""):
        return body_html, parts
    out = _DATA_IMG.sub(rep, body_html)
    if sum(len(d) for _, _, d in parts) > MAX_INLINE_TOTAL:
        raise MailError("Obrazki w treści są za duże (razem ponad 20 MB).")
    # Inne obrazki data: (np. SVG) nie wyjda poprawnie u odbiorcy: usuwamy je z tresci.
    return _DATA_IMG_OTHER.sub("", out), parts


def send(db: Session, acc: MailAccount, to: str, subject: str, body: str, cc: str = "",
         attachments: list[tuple[str, str, bytes]] | None = None, in_reply_to: str = "",
         invoice_id: int | None = None, brand=None, quote: dict | None = None, body_html: str = "",
         reply_to: str = "") -> MailMessage:
    to_list = _valid_list(to)
    cc_list = _valid_list(cc)
    if not to_list:
        raise MailError("Podaj adres odbiorcy.")
    msg = EmailMessage()
    msg["From"] = email.utils.formataddr((acc.display_name, acc.email)) if acc.display_name else acc.email
    msg["To"] = ", ".join(to_list)
    if cc_list:
        msg["Cc"] = ", ".join(cc_list)
    msg["Subject"] = subject or ""
    if reply_to and _valid_list(reply_to):
        # Np. wiadomosc z formularza na sygnavo.com: "Odpowiedz" trafia do nadawcy formularza.
        msg["Reply-To"] = _valid_list(reply_to)[0]
    msg["Date"] = email.utils.formatdate(localtime=True)
    msg["Message-ID"] = email.utils.make_msgid(domain=acc.email.split("@")[-1])
    if in_reply_to:
        msg["In-Reply-To"] = in_reply_to
        msg["References"] = in_reply_to
    text = body or ""
    # Nic nie doklejamy przy wysylce: podpis i stopka sa w tresci szablonu (wlasciciel 2.12.2026).
    # Logo tylko tam, gdzie uzytkownik wstawil {logo} w szablonie (albo [logo firmy] w tresci), np. w stopce.
    company = db.get(Company, acc.company_id) if acc.company_id else None
    # Marka: wybrana przy wysylce (np. marka faktury) albo domyslna marka skrzynki; inaczej logo firmy.
    if brand is None or (company is not None and brand.company_id != company.id):
        brand = acc.brand
    body_html = clean_html(body_html) if (body_html or "").strip() else ""
    if body_html and not (body or "").strip():
        text = html_to_text(body_html)
    body_html, inline_imgs = embed_images(body_html, acc.email.split("@")[-1])
    has_mark = LOGO_MARK in text or LOGO_MARK in body_html
    logo_data, logo_type = brands.mail_logo(*brands.logo(company, brand)) if has_mark else (None, None)
    plain = re.sub(r"[ \t]*" + re.escape(LOGO_MARK) + r"[ \t]*\n?", "", text) if has_mark else text
    # Odpowiedz: w tekscie cytat "> ", w HTML oryginal w szarym blockquote (jak Gmail).
    if quote and quote.get("fwd"):
        # Przekazanie dalej: naglowek "Przekazana wiadomosc" i tresc oryginalu bez "> ".
        plain = (plain.rstrip() + "\n\n" if plain.strip() else "") + quote["header"] + "\n\n" + quote["text"] + "\n"
    elif quote:
        plain = plain.rstrip() + "\n\n" + quote["header"] + "\n" + quote["text"] + "\n"
    msg.set_content(plain)
    if body_html or (has_mark and logo_data) or quote:
        if not body_html:
            body_html = html.escape(text).replace("\n", "<br>\n")
        cid = None
        if has_mark and logo_data:
            cid = email.utils.make_msgid(domain=acc.email.split("@")[-1])
            img = (f'<img src="cid:{cid[1:-1]}" alt="{html.escape(brands.alt(company, brand))}" '
                   'style="max-height:56px;max-width:220px;border:0">')
            body_html = body_html.replace(html.escape(LOGO_MARK), img)
        else:
            body_html = re.sub(r"[ \t]*" + re.escape(html.escape(LOGO_MARK)) + r"[ \t]*(<br>\n)?", "", body_html)
        if quote and quote.get("fwd"):
            body_html += ('<br>\n<div class="gmail_quote"><div>' + html.escape(quote["header"]).replace("\n", "<br>\n")
                          + '</div><br>\n<div>' + quote["html"] + '</div></div>')
        elif quote:
            body_html += ('<br>\n<div class="gmail_quote"><div>' + html.escape(quote["header"]) + '</div>'
                          f'<blockquote class="gmail_quote" style="{QUOTE_STYLE}">' + quote["html"] + '</blockquote></div>')
        msg.add_alternative(
            '<div style="font-family:Arial,Helvetica,sans-serif;font-size:14px;line-height:1.5;color:#111">'
            f'{body_html}</div>', subtype="html")
        if cid:
            main, _, sub = (logo_type or "image/png").partition("/")
            msg.get_payload()[1].add_related(logo_data, maintype=main, subtype=sub or "png", cid=cid)
        for n, (icid, ictype, idata) in enumerate(inline_imgs, 1):
            # Obrazki wstawione w tresc (zrzuty ekranu): w miejscu, w ktorym je wstawiono, nie jako zalacznik.
            main, _, sub = ictype.partition("/")
            msg.get_payload()[1].add_related(idata, maintype=main, subtype=sub, cid=f"<{icid}>", disposition="inline",
                                             filename=f"obraz-{n}.{'jpg' if sub == 'jpeg' else sub}")
        for icid, ictype, idata in (quote or {}).get("inline") or []:
            # Przekazanie dalej: obrazki z tresci oryginalu (logo w stopce, zrzuty) jako czesci HTML.
            if idata:
                main, _, sub = (ictype or "image/png").partition("/")
                msg.get_payload()[1].add_related(idata, maintype=main, subtype=sub or "png", cid=f"<{icid}>")
    for name, ctype, data in attachments or []:
        main, _, sub = (ctype or "application/octet-stream").partition("/")
        msg.add_attachment(data, maintype=main, subtype=sub or "octet-stream", filename=name)
    raw = msg.as_bytes()
    s = connect_smtp(acc)
    refused: dict = {}
    try:
        refused = s.send_message(msg) or {}
    except (smtplib.SMTPException, OSError) as e:
        raise MailError(f"Wysyłka nie powiodła się: {e}") from e
    finally:
        try:
            s.quit()
        except Exception:  # noqa: BLE001
            pass
    # Kopia w wyslanych (Gmail zapisuje sam).
    if "gmail" not in (acc.smtp_host or "").lower():
        try:
            m = connect_imap(acc)
            try:
                folder = sent_folder(m)
                if folder:
                    m.append(_quote(folder), "(\\Seen)", imaplib.Time2Internaldate(time.time()), raw)
            finally:
                m.logout()
        except Exception:  # noqa: BLE001  (wiadomosc juz wyslana; brak kopii nie jest bledem wysylki)
            pass
    stored = store(db, acc, raw, "", None, "out", seen=True)
    if stored is not None and invoice_id:
        stored.invoice_id = invoice_id
    if stored is not None:
        stored.dsn_track = True
        if refused and isinstance(refused, dict):
            # Serwer nadawcy od razu odrzucil czesc adresow (pozostale wyszly).
            dsn.apply(stored, {"state": "bounced", "recipients": [
                {"addr": str(a).lower(), "status": "", "diag": f"{c[0]} {c[1].decode('utf-8', 'replace') if isinstance(c[1], bytes) else c[1]}"
                 if isinstance(c, tuple) and len(c) == 2 else str(c)} for a, c in refused.items()]}, None)
    db.flush()
    return stored

