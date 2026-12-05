"""Status doreczenia wyslanych maili: zwroty (bounce) od serwerow poczty.

Co wiemy na pewno i skad:
- Nasz serwer SMTP przyjal mail -> "wysłany". Serwer odbiorcy nie odpowiada nam bezposrednio.
- Gdy serwer odbiorcy odrzuci mail (zly adres, pelna skrzynka, blokada), serwer poczty nadawcy odsyla do
  skrzynki zwrot (DSN, RFC 3464: multipart/report; report-type=delivery-status) albo zwykly mail od
  MAILER-DAEMON z naglowkami oryginalu. Laczymy go z naszym mailem po Message-ID oryginalu (z czesci
  message/rfc822 / text/rfc822-headers, In-Reply-To/References albo z tekstu), a gdy go brak: po adresie
  odbiorcy i czasie.
- "Opozniony" (Action: delayed): serwer odbiorcy chwilowo nie przyjmuje, poczta probuje dalej.
- "Doreczony": minelo DELIVERED_AFTER od wysylki i nie wrocil zaden zwrot. Serwery odrzucaja zwykle od razu,
  wiec to bardzo pewna przeslanka, ale nie potwierdzenie od odbiorcy (Gmail ani wiekszosc serwerow nie wysyla
  potwierdzen doreczenia). Pozny zwrot zmienia status na "odrzucony".
Nie ma tu sledzenia otwarcia (piksele): Sygnavo tego nie robi.
"""
from __future__ import annotations

import datetime as dt
import email
import email.policy
import email.utils
import re

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..models import Company, MailAccount, MailMessage
from zoneinfo import ZoneInfo

LOCAL_TZ = ZoneInfo("Europe/Warsaw")

DELIVERED_AFTER = dt.timedelta(minutes=30)
MATCH_WINDOW = dt.timedelta(days=7)
RESCAN_DAYS = 14


def now_local() -> dt.datetime:
    """Czas polski bez strefy, jak daty maili w bazie."""
    return dt.datetime.now(LOCAL_TZ).replace(tzinfo=None)

_DAEMON = re.compile(r"^(mailer-daemon|postmaster|mail-daemon|maildaemon|mailerdaemon|bounce[s]?|"
                     r"mail\.delivery|mdaemon)\b", re.I)
_SUBJECT = re.compile(r"undeliver|undelivered|delivery status notification|delivery (has )?failed|"
                      r"mail delivery failed|returned mail|returned to sender|failure notice|delivery failure|"
                      r"could not be delivered|non[- ]?delivery|niedostarcz|nie dostarczon|nie zosta(ł|l)a dostarczona|"
                      r"zwrot wiadomo|delayed mail|delivery delayed|warning: message .* delayed", re.I)
_MSGID = re.compile(r"^\s*message-id:\s*(<[^>\s]+>)", re.I | re.M)
_STATUS = re.compile(r"\b([245])\.(\d{1,3})\.(\d{1,3})\b")
_SMTP_CODE = re.compile(r"\b([45]\d\d)[ -]")
_ADDR = re.compile(r"[A-Za-z0-9._%+'=-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")

LABELS = {
    "sent": "Wysłany",
    "delivered": "Doręczony",
    "bounced": "Odrzucony",
    "delayed": "Opóźniony",
}


def _hdr(msg, name: str) -> str:
    try:
        v = msg.get(name)
        return str(v) if v is not None else ""
    except Exception:  # noqa: BLE001
        return ""


def _from_addr(msg) -> str:
    pairs = email.utils.getaddresses([_hdr(msg, "From")])
    return (pairs[0][1] if pairs else "").strip().lower()


def looks_like_bounce(from_addr: str, subject: str, content_type: str = "") -> bool:
    """Zwrot od serwera poczty (nie od czlowieka)."""
    local = (from_addr or "").split("@")[0]
    if "report-type=delivery-status" in (content_type or "").lower().replace(" ", "").replace('"', ""):
        return True
    return bool(_DAEMON.match(local)) and bool(_SUBJECT.search(subject or "")) or (
        bool(_DAEMON.match(local)) and not subject)


def _text(part) -> str:
    try:
        c = part.get_content()
        return c if isinstance(c, str) else (c.decode("utf-8", "replace") if isinstance(c, bytes) else str(c))
    except Exception:  # noqa: BLE001
        p = part.get_payload(decode=True) or b""
        return p.decode("utf-8", "replace") if isinstance(p, bytes) else str(p)


def _delivery_status_blocks(part) -> list[dict]:
    """Czesc message/delivery-status: pola grupami (pierwsza grupa dotyczy wiadomosci, kolejne odbiorcow)."""
    raw = part.get_payload()
    texts = []
    if isinstance(raw, list):
        # email pakuje kazda grupe pol jako osobny "Message"
        for sub in raw:
            texts.append("\n".join(f"{k}: {v}" for k, v in sub.items()))
    else:
        p = part.get_payload(decode=True)
        texts.append(p.decode("utf-8", "replace") if isinstance(p, bytes) else str(raw or ""))
    out = []
    for t in texts:
        for block in re.split(r"\n\s*\n", t.replace("\r\n", "\n")):
            fields: dict[str, str] = {}
            last = None
            for line in block.split("\n"):
                if line[:1] in (" ", "\t") and last:
                    fields[last] += " " + line.strip()
                    continue
                k, sep, v = line.partition(":")
                if sep:
                    last = k.strip().lower()
                    fields[last] = v.strip()
            if fields:
                out.append(fields)
    return out


def _addr_of(field: str) -> str:
    # "rfc822; jan@example.com"
    v = field.split(";", 1)[-1].strip().strip("<>")
    m = _ADDR.search(v)
    return m.group(0).lower() if m else ""


def parse(raw: bytes) -> dict | None:
    """Zwrot z surowego maila. Zwraca {"msgid", "state": bounced|delayed, "recipients": [{addr, status, diag}],
    "subject"} albo None, gdy to nie jest zwrot."""
    msg = email.message_from_bytes(raw, policy=email.policy.default)
    ctype = _hdr(msg, "Content-Type")
    subject = _hdr(msg, "Subject")
    if not looks_like_bounce(_from_addr(msg), subject, ctype):
        return None
    msgid = ""
    orig_subject = ""
    recipients: list[dict] = []
    actions: list[str] = []
    texts: list[str] = []
    for part in msg.walk():
        ct = part.get_content_type()
        if ct == "message/delivery-status":
            for f in _delivery_status_blocks(part):
                if "final-recipient" in f or "original-recipient" in f:
                    addr = _addr_of(f.get("final-recipient") or f.get("original-recipient") or "")
                    action = (f.get("action") or "").lower().split()[0] if f.get("action") else ""
                    actions.append(action)
                    if action in ("delivered", "relayed", "expanded"):
                        continue
                    recipients.append({"addr": addr, "status": (f.get("status") or "").split()[0] if f.get("status") else "",
                                       "diag": (f.get("diagnostic-code") or "").split(";", 1)[-1].strip()[:400],
                                       "action": action})
        elif ct == "message/rfc822":
            inner = part.get_payload()
            inner = inner[0] if isinstance(inner, list) and inner else inner
            if inner is not None and hasattr(inner, "get"):
                msgid = msgid or _hdr(inner, "Message-ID").strip()
                orig_subject = orig_subject or _hdr(inner, "Subject")
        elif ct in ("text/rfc822-headers", "text/rfc822-header"):
            t = _text(part)
            m = _MSGID.search(t)
            if m:
                msgid = msgid or m.group(1)
            s = re.search(r"^subject:\s*(.+)$", t, re.I | re.M)
            if s and not orig_subject:
                orig_subject = s.group(1).strip()
        elif ct == "text/plain":
            texts.append(_text(part))
    body = "\n".join(texts)
    if not msgid:
        m = _MSGID.search(body)
        if m:
            msgid = m.group(1)
    if not msgid:
        # Gmail i czesc serwerow dopisuje In-Reply-To / References do oryginalu
        refs = (_hdr(msg, "In-Reply-To") + " " + _hdr(msg, "References")).split()
        own = _hdr(msg, "Message-ID").strip()
        msgid = next((r for r in refs if r.startswith("<") and r != own), "")
    if not recipients:
        failed = [a.strip().lower() for a in _hdr(msg, "X-Failed-Recipients").split(",") if a.strip()]
        if not failed:
            failed = _addrs_from_text(body)
        st = _STATUS.search(body)
        recipients = [{"addr": a, "status": st.group(0) if st else "", "diag": _diag_from_text(body, a), "action": ""}
                      for a in failed]
    if actions and all(a == "delayed" for a in actions if a not in ("delivered", "relayed", "expanded")) \
            and any(a == "delayed" for a in actions):
        state = "delayed"
    elif not actions and re.search(r"delay|opóźni|opozni|will (continue|retry)|still trying|warning", subject + " " + body[:600], re.I) \
            and not re.search(r"permanent|failed permanently|could not be delivered|nie zosta", body[:1500], re.I):
        state = "delayed"
    else:
        state = "bounced"
    if not recipients and not msgid:
        return None
    return {"msgid": msgid[:300], "state": state, "recipients": recipients, "subject": orig_subject[:300]}


def _addrs_from_text(body: str) -> list[str]:
    """Adresy, ktore nie doszly, z tekstu zwrotu (Exim: "The following address(es) failed:", Postfix:
    "<jan@x.pl>: host ... said: 550 ...", Gmail: "(jan@x.pl)")."""
    head = body.split("Return-path:")[0].split("Received:")[0]
    head = re.split(r"^-{2,}.*original message|^\s*-+\s*$", head, flags=re.I | re.M)[0] or head
    out = []
    for a in _ADDR.findall(head):
        a = a.lower()
        if a not in out and not _DAEMON.match(a.split("@")[0]):
            out.append(a)
    return out[:10]


def _diag_from_text(body: str, addr: str) -> str:
    lines = [ln.strip() for ln in body.replace("\r", "").split("\n") if ln.strip()]
    for i, ln in enumerate(lines):
        if _SMTP_CODE.search(ln) and (i < 40):
            return " ".join(lines[i:i + 3])[:400]
    return ""


def reason(rcpt: dict) -> str:
    """Krotki powod po polsku (pelny komunikat serwera zostaje w diag)."""
    st = rcpt.get("status") or ""
    diag = (rcpt.get("diag") or "").lower()
    both = st + " " + diag
    if re.search(r"\b[45]\.2\.2\b|mailbox (is )?full|quota|over ?quota|skrzynka .*pełna|konto jest pe", both):
        return "skrzynka odbiorcy jest pełna"
    if re.search(r"\b5\.1\.2\b|domain (not found|does not exist)|host not found|no such domain|nie znaleziono domeny|"
                 r"nxdomain|unrouteable", both):
        return "nie ma takiej domeny"
    if re.search(r"\b5\.1\.[01]\b|user unknown|no such user|does not exist|unknown user|recipient address rejected|"
                 r"address not found|nie znaleziono adresu|invalid recipient|mailbox unavailable|account.*disabled|"
                 r"mailbox not found", both):
        return "nie ma takiego adresu"
    if re.search(r"\b5\.3\.4\b|\b5\.2\.3\b|too (big|large)|size limit|message size", both):
        return "mail jest za duży dla serwera odbiorcy"
    if re.search(r"\b5\.7\.\d+\b|spam|blocked|block|policy|rejected|reputation|dmarc|spf|denied", both):
        return "serwer odbiorcy zablokował mail"
    if st.startswith("4"):
        return "serwer odbiorcy chwilowo nie przyjmuje"
    return "serwer odbiorcy odrzucił mail"


def _company_account_ids(db: Session, acc: MailAccount) -> list[int]:
    company = db.get(Company, acc.company_id) if acc.company_id else None
    if company is not None and company.organisation_id:
        comp_ids = select(Company.id).where(Company.organisation_id == company.organisation_id)
    else:
        comp_ids = select(Company.id).where(Company.id == acc.company_id)
    return list(db.scalars(select(MailAccount.id).where(MailAccount.company_id.in_(comp_ids))))


def find_original(db: Session, acc: MailAccount, info: dict, bounce_date: dt.datetime | None) -> MailMessage | None:
    ids = _company_account_ids(db, acc)
    if not ids:
        return None
    if info.get("msgid"):
        m = db.scalar(select(MailMessage).where(MailMessage.account_id.in_(ids), MailMessage.direction == "out",
                                                MailMessage.message_id == info["msgid"]).order_by(MailMessage.id.desc()))
        if m is not None:
            return m
    # Bez Message-ID: najnowszy nasz mail do tego adresu przed zwrotem (w oknie MATCH_WINDOW).
    addrs = [r["addr"] for r in info.get("recipients") or [] if r.get("addr")]
    if not addrs:
        return None
    when = bounce_date or now_local()
    q = select(MailMessage).where(MailMessage.account_id.in_(ids), MailMessage.direction == "out",
                                  MailMessage.date <= when + dt.timedelta(minutes=5),
                                  MailMessage.date >= when - MATCH_WINDOW,
                                  or_(*[MailMessage.to_addrs.ilike(f"%{a}%") for a in addrs],
                                      *[MailMessage.cc_addrs.ilike(f"%{a}%") for a in addrs]))
    if info.get("subject"):
        cand = db.scalar(q.where(MailMessage.subject == info["subject"]).order_by(MailMessage.date.desc()))
        if cand is not None:
            return cand
    return db.scalar(q.order_by(MailMessage.date.desc()))


def apply(orig: MailMessage, info: dict, bounce: MailMessage | None) -> None:
    """Zapisuje zwrot na wyslanym mailu. Odrzucenie wygrywa z opoznieniem; pozniejsze opoznienie nie cofa odrzucenia."""
    if orig.dsn_state == "bounced" and info["state"] == "delayed":
        return
    rcpts = info.get("recipients") or []
    total = len([a for a in re.split(r"[,;]", (orig.to_addrs or "") + "," + (orig.cc_addrs or "")) if "@" in a])
    failed = [r["addr"] for r in rcpts if r.get("addr")]
    orig.dsn_state = info["state"]
    why = reason(rcpts[0]) if rcpts else "serwer odbiorcy odrzucił mail"
    if info["state"] == "delayed":
        why = "serwer odbiorcy chwilowo nie przyjmuje, poczta próbuje dalej"
    if failed and total > 1:
        why += f" ({', '.join(failed[:3])}; {len(failed)} z {total} adresów)"
    elif failed:
        why += f" ({failed[0]})"
    orig.dsn_reason = why[:300]
    orig.dsn_detail = "\n".join(f"{r.get('addr', '')}: {r.get('status', '')} {r.get('diag', '')}".strip()
                                for r in rcpts)[:2000]
    orig.dsn_at = bounce.date if bounce is not None and bounce.date else now_local()
    if bounce is not None:
        orig.dsn_mail_id = bounce.id
    orig.dsn_track = True


def handle_incoming(db: Session, acc: MailAccount, raw: bytes, stored: MailMessage) -> bool:
    """Wywolywane dla kazdego nowego maila odebranego: jesli to zwrot, zapisuje status na oryginale."""
    if not _DAEMON.match((stored.from_addr or "").split("@")[0]) and b"delivery-status" not in raw[:20000].lower():
        return False  # zwykly mail: bez drugiego parsowania
    try:
        info = parse(raw)
    except Exception:  # noqa: BLE001  (zle zbudowany zwrot nie moze zatrzymac pobierania poczty)
        return False
    if not info:
        return False
    if stored.id is None:
        db.add(stored)
        db.flush()
    orig = find_original(db, acc, info, stored.date)
    if orig is None:
        return False
    apply(orig, info, stored)
    stored.dsn_for_id = orig.id
    return True


def status(m: MailMessage, now: dt.datetime | None = None) -> dict | None:
    """Status do pokazania przy wyslanym mailu: {"key", "label", "title"} albo None (mail sprzed funkcji)."""
    if m.direction != "out" or not m.dsn_track:
        return None
    if m.dsn_state in ("bounced", "delayed"):
        return {"key": m.dsn_state, "label": LABELS[m.dsn_state], "reason": m.dsn_reason or "",
                "title": (LABELS[m.dsn_state] + ": " + (m.dsn_reason or "")).strip(": ")}
    now = now or now_local()
    if m.date and now - m.date < DELIVERED_AFTER:
        return {"key": "sent", "label": LABELS["sent"],
                "title": "Wysłany. Czekamy na serwer odbiorcy (zwykle odrzuca od razu, jeśli adres jest zły)."}
    return {"key": "delivered", "label": LABELS["delivered"],
            "title": "Serwer odbiorcy przyjął mail (nie wrócił żaden zwrot). To nie znaczy, że ktoś go już przeczytał."}


def parse_stored(m: MailMessage) -> dict | None:
    """Zwrot z zapisanego maila (bez surowej wiadomosci): tekst, In-Reply-To. Dla zwrotow pobranych, zanim
    Sygnavo zaczelo je rozpoznawac, i takich, ktorych nie dalo sie polaczyc przy pobraniu."""
    if not looks_like_bounce(m.from_addr or "", m.subject or ""):
        return None
    body = m.body_text or ""
    mm = _MSGID.search(body)
    msgid = mm.group(1) if mm else ""
    if not msgid and (m.in_reply_to or "").startswith("<"):
        msgid = m.in_reply_to
    addrs = _addrs_from_text(body)
    st = _STATUS.search(body)
    rcpts = [{"addr": a, "status": st.group(0) if st else "", "diag": _diag_from_text(body, a), "action": ""}
             for a in addrs if a != (m.to_addrs or "").strip().lower()]
    delayed = bool(re.search(r"delay|opóźni|opozni|will (continue|retry)|still trying", (m.subject or "") + " " + body[:600], re.I)) \
        and not re.search(r"permanent|failed permanently|could not be delivered|nie zosta", body[:1500], re.I)
    if not msgid and not rcpts:
        return None
    s = re.search(r"^subject:\s*(.+)$", body, re.I | re.M)
    return {"msgid": msgid[:300], "state": "delayed" if delayed else "bounced", "recipients": rcpts,
            "subject": s.group(1).strip()[:300] if s else ""}


def rescan(db: Session, acc: MailAccount, days: int = RESCAN_DAYS) -> int:
    """Laczy niepolaczone zwroty z ostatnich dni z wyslanymi mailami. Zwraca liczbe polaczonych."""
    since = now_local() - dt.timedelta(days=days)
    q = select(MailMessage).where(MailMessage.account_id == acc.id, MailMessage.direction == "in",
                                  MailMessage.dsn_for_id.is_(None), MailMessage.date >= since,
                                  or_(*[MailMessage.from_addr.ilike(p + "%") for p in
                                        ("mailer-daemon", "postmaster", "mail-daemon", "maildaemon", "bounce", "mdaemon")]))
    n = 0
    for b in db.scalars(q):
        info = parse_stored(b)
        if not info:
            continue
        orig = find_original(db, acc, info, b.date)
        if orig is None or not orig.dsn_track:
            continue
        apply(orig, info, b)
        b.dsn_for_id = orig.id
        n += 1
    return n
