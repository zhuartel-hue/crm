"""Podpisy osob w mailach (szablony rodzaju "podpis", znacznik {podpis}).

Zaklada podpisy "Podpis – <imie i nazwisko>" (Pozdrawiam, osoba, pod spodem {stopka} skrzynki) i podpina wybrany
podpis do szablonu: koncowka "Pozdrawiam / [osoba] / {stopka}" zamienia sie na {podpis}. Dane osob podaje sie
w wywolaniu, nic na sztywno w kodzie.

    python -m app.mail_footers --firma <NIP> --dodaj "Imię Nazwisko" [--dodaj ...] [--szablon <id> --podpis "Imię Nazwisko"] [--dry-run]
"""
from __future__ import annotations

import argparse
import re
import sys

from sqlalchemy import select

from .models import Company, EmailTemplate

# Odstepy miedzy liniami: <br>, akapity i bloki z edytora (<div>, <p>), spacje. Na koncu moga zostac zamykajace tagi.
SEP = r"(?:<br\s*/?>|</?(?:div|p|span)\b[^>]*>|\s|&nbsp;)*"
LEAD = r"(?:<br\s*/?>|</(?:div|p|span)>|\s|&nbsp;)*"  # przed pozdrowieniem bez otwierajacych tagow (zostaja zbalansowane)
TAIL = LEAD + r"Pozdrawiam[,.!]?" + SEP + r"(?:{name}" + SEP + r")?\{{stopka\}}((?:\s|</(?:div|p|span)>)*)$"


def footer_name(person: str) -> str:
    return f"Podpis – {person}"


def ensure_footer(db, company: Company, person: str) -> tuple[EmailTemplate, bool]:
    name = footer_name(person)
    f = db.scalar(select(EmailTemplate).where(EmailTemplate.company_id == company.id, EmailTemplate.kind == "podpis",
                                              EmailTemplate.name == name))
    if f is not None:
        return f, False
    import html as _h
    from .mail.service import html_to_text
    body = f"Pozdrawiam<br>{_h.escape(person, quote=False)}<br>{{stopka}}"
    f = EmailTemplate(company_id=company.id, kind="podpis", name=name, subject="", body_html=body,
                      body=html_to_text(body), is_default=False)
    db.add(f)
    db.flush()
    return f, True


def attach(db, company: Company, template_id: int, footer: EmailTemplate, person: str) -> str:
    """Podpina podpis do szablonu; koncowke z pozdrowieniem i {stopka} zamienia na {podpis}. Inaczej nic nie zmienia."""
    import html as _h
    from .mail_templates import body_html as mail_templates_body
    from .mail.service import html_to_text
    t = db.get(EmailTemplate, template_id)
    if t is None or t.company_id != company.id or t.kind == "podpis":
        raise SystemExit(f"Szablon {template_id} nie należy do firmy {company.nip} albo jest podpisem.")
    if t.footer_id == footer.id and "{podpis}" in (t.body_html or ""):
        return f"„{t.name}”: już ma {footer.name}"
    html = mail_templates_body(t)
    pat = re.compile(TAIL.format(name=re.escape(_h.escape(person, quote=False))))
    m = pat.search(html)
    if m is None:
        raise SystemExit(f"„{t.name}”: treść nie kończy się na „Pozdrawiam … {{stopka}}”, nic nie zmieniam:\n{html[-300:]}")
    base = html[:m.start()]
    gap = "" if re.search(r"(?:<br\s*/?>|</(?:div|p)>)\s*$", base) else "<br><br>"  # odstep tylko gdy go brak
    t.body_html = base + gap + "{podpis}" + m.group(1)
    t.body = html_to_text(t.body_html)
    t.footer_id = footer.id
    return f"„{t.name}”: końcówka → {{podpis}} ({footer.name})"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--firma", required=True, help="NIP firmy")
    ap.add_argument("--dodaj", action="append", default=[], help="osoba: Imię Nazwisko (można kilka razy)")
    ap.add_argument("--szablon", type=int, help="id szablonu, do którego podpiąć podpis")
    ap.add_argument("--podpis", help="osoba, której podpis podpiąć do --szablon")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    from .db import SessionLocal
    with SessionLocal() as db:
        c = db.scalar(select(Company).where(Company.nip == a.firma))
        if c is None:
            print(f"Brak firmy {a.firma}", file=sys.stderr)
            return 1
        people = list(dict.fromkeys(a.dodaj + ([a.podpis] if a.podpis else [])))
        made = {}
        for person in people:
            f, new = ensure_footer(db, c, person)
            made[person] = f
            print(("dodaję " if new else "jest już ") + f.name)
        if a.szablon:
            if not a.podpis:
                print("Podaj --podpis dla --szablon", file=sys.stderr)
                return 1
            print(attach(db, c, a.szablon, made[a.podpis], a.podpis))
        if a.dry_run:
            db.rollback()
            print("(dry-run: nic nie zapisano)")
        else:
            db.commit()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
