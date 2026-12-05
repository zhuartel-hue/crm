"""Modul "Dokumenty": foldery i pliki firmy (wlasciciel 2026-12-05, wariant 3).

- W cenie od planu Firma; w planach Start i Faktury platny dodatek (app/plan_change.py, features.DOCS_ADDON_PRICE).
- Pliki jak wszystkie inne: w szyfrowanym magazynie plikow (app/storage.py) albo w bazie, wliczane do miejsca
  na dane organizacji (app/quota.py, app/storage_usage.py). Ponad limitem nowy plik nie wejdzie.
- Usuniety plik trafia do kosza i wraca jednym kliknieciem; po TRASH_DAYS dniach zadanie w tle kasuje go na stale.
  Na stale (od razu) moze usunac tylko wlasciciel.
- Kazdy plik moze byc powiazany z kontrahentem i umowa: widac go wtedy na karcie kontrahenta (zakladka Pliki).
- Kazda zmiana trafia do dziennika (audit).
- Dostep: modul "dokumenty" (features) i role (app/users.py): wlasciciel, ksiegowosc, handlowiec; bez magazynu
  i pracownika. Dane tylko biezacej firmy (tenancy + sprawdzenie company_id).
"""
from __future__ import annotations

import datetime as dt
import os
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from . import clock, quota
from .db import get_db
from .models import AuditLog, Contractor, DocFolder, Document, RecurringInvoice
from .search import fold, folded
from .services import audit

router = APIRouter()
FEATURE = "dokumenty"
MAX_FILE = 25 * 1024 * 1024
TRASH_DAYS = 30
MAX_DEPTH = 6
INLINE = {"application/pdf", "image/jpeg", "image/png", "image/webp", "image/gif"}
IMAGES = {"image/jpeg", "image/png", "image/webp", "image/gif"}
_MAGIC = ((b"%PDF", "application/pdf"), (b"\xff\xd8\xff", "image/jpeg"), (b"\x89PNG", "image/png"),
          (b"GIF8", "image/gif"))


def _m():
    from . import main

    return main


def now() -> dt.datetime:
    return dt.datetime.now(dt.UTC).replace(tzinfo=None)


# --- logika -----------------------------------------------------------------------------------------


def content_type(raw: bytes, declared: str | None) -> str:
    for magic, ctype in _MAGIC:
        if raw.startswith(magic):
            return ctype
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "image/webp"
    ctype = (declared or "").split(";")[0].strip().lower()[:100]
    # Deklarowany typ obrazka/PDF bez zgodnej sygnatury traktujemy jak zwykly plik (bez podgladu w przegladarce).
    return "application/octet-stream" if not ctype or ctype in INLINE else ctype


def folder_path(db: Session, folder: DocFolder | None) -> list[DocFolder]:
    out = []
    while folder is not None and len(out) < 50:
        out.append(folder)
        folder = db.get(DocFolder, folder.parent_id) if folder.parent_id else None
    return list(reversed(out))


def all_folders(db: Session, company_id: int) -> list[tuple[DocFolder, str]]:
    """Wszystkie foldery firmy jako (folder, pelna sciezka), posortowane po sciezce: do list wyboru."""
    rows = db.scalars(select(DocFolder).where(DocFolder.company_id == company_id)).all()
    by_id = {f.id: f for f in rows}

    def path(f: DocFolder) -> str:
        parts, seen = [], set()
        while f is not None and f.id not in seen:
            seen.add(f.id)
            parts.append(f.name)
            f = by_id.get(f.parent_id) if f.parent_id else None
        return " / ".join(reversed(parts))

    return sorted(((f, path(f)) for f in rows), key=lambda x: fold(x[1]))


def descendants(db: Session, folder: DocFolder) -> set[int]:
    """Id folderu i wszystkich jego podfolderow."""
    out, todo = {folder.id}, [folder.id]
    while todo:
        kids = db.scalars(select(DocFolder.id).where(DocFolder.parent_id.in_(todo))).all()
        todo = [k for k in kids if k not in out]
        out.update(todo)
    return out


def clean_name(name: str) -> str:
    return " ".join((name or "").replace("/", "-").split())[:120]


def make_folder(db: Session, company_id: int, name: str, parent: DocFolder | None, actor: str) -> DocFolder:
    name = clean_name(name)
    if not name:
        raise ValueError("Podaj nazwę folderu.")
    if parent is not None and len(folder_path(db, parent)) >= MAX_DEPTH:
        raise ValueError(f"Najwyżej {MAX_DEPTH} poziomów folderów.")
    if _sibling_named(db, company_id, parent.id if parent else None, name):
        raise ValueError(f"Folder „{name}” już tu jest.")
    f = DocFolder(company_id=company_id, parent_id=parent.id if parent else None, name=name, created_by=actor[:100])
    db.add(f)
    db.flush()
    return f


def _sibling_named(db: Session, company_id: int, parent_id: int | None, name: str, skip: int | None = None) -> bool:
    q = select(DocFolder).where(DocFolder.company_id == company_id,
                                DocFolder.parent_id.is_(None) if parent_id is None else DocFolder.parent_id == parent_id)
    return any(fold(f.name) == fold(name) and f.id != skip for f in db.scalars(q))


def folder_empty(db: Session, folder: DocFolder) -> bool:
    if db.scalar(select(DocFolder.id).where(DocFolder.parent_id == folder.id).limit(1)):
        return False
    return not db.scalar(select(Document.id).where(Document.folder_id == folder.id, Document.deleted_at.is_(None))
                         .limit(1))


def list_documents(db: Session, company_id: int, folder_id: int | None, q: str = "", trash: bool = False,
                   contractor_id: int | None = None) -> list[Document]:
    stmt = select(Document).where(Document.company_id == company_id)
    stmt = stmt.where(Document.deleted_at.is_not(None) if trash else Document.deleted_at.is_(None))
    if contractor_id:
        stmt = stmt.where(Document.contractor_id == contractor_id)
    q = (q or "").strip()
    if q:
        like = f"%{fold(q)}%"
        stmt = stmt.outerjoin(Contractor, Contractor.id == Document.contractor_id).where(or_(
            folded(Document.title).like(like), folded(Document.filename).like(like), folded(Document.note).like(like),
            folded(Contractor.name).like(like), folded(Contractor.short_name).like(like)))
    elif not trash and not contractor_id:
        stmt = stmt.where(Document.folder_id.is_(None) if folder_id is None else Document.folder_id == folder_id)
    order = Document.deleted_at.desc() if trash else Document.created_at.desc()
    return list(db.scalars(stmt.order_by(order, Document.id.desc()).limit(500)))


def as_dict(d: Document, base: str = "") -> dict:
    return {"id": d.id, "company_id": d.company_id, "title": d.title, "filename": d.filename,
            "content_type": d.content_type, "size": d.size, "folder_id": d.folder_id, "contractor_id": d.contractor_id,
            "recurring_id": d.recurring_id, "note": d.note,
            "created_at": d.created_at.isoformat() if d.created_at else None,
            "url": f"{base}/dokumenty/{d.id}", "file_api": f"{base}/api/v1/documents/{d.id}/file"}


def purge_trash(db: Session, at: dt.datetime | None = None) -> int:
    """Kasuje na stale pliki dluzej niz TRASH_DAYS w koszu (zadanie w tle; obiekt w magazynie sprzata storage)."""
    limit = (at or now()) - dt.timedelta(days=TRASH_DAYS)
    rows = db.scalars(select(Document).where(Document.deleted_at.is_not(None), Document.deleted_at < limit)).all()
    for d in rows:
        audit(db, "Sygnavo (kosz)", "document.purge", f"Kosz: po {TRASH_DAYS} dniach usunięto „{d.title}” ({d.filename})",
              company_id=d.company_id, entity="document", entity_id=d.id)
        db.delete(d)
    db.commit()
    return len(rows)


def run_job(db: Session) -> int:
    from . import tenancy

    with tenancy.scope(None):
        return purge_trash(db)


# --- strony -----------------------------------------------------------------------------------------


def _company(request: Request, db: Session):
    return _m().current_company(request, db)


def _actor(request: Request) -> str:
    return _m().web_actor(request)


def _flash(request: Request, text: str) -> None:
    _m().flash(request, text)


def _go(url: str):
    return _m().redirect(url)


def _role(request: Request) -> str:
    return request.session.get("role", "wlasciciel")


def _folder(db: Session, request: Request, fid) -> DocFolder | None:
    """Folder biezacej firmy albo None (folder glowny). Cudzy albo nieistniejacy: 404."""
    if fid in (None, "", 0, "0"):
        return None
    try:
        f = db.get(DocFolder, int(fid))
    except (TypeError, ValueError):
        raise HTTPException(404)
    if f is None or f.company_id != _company(request, db).id:
        raise HTTPException(404)
    return f


def _doc(db: Session, request: Request, did: int) -> Document:
    d = db.get(Document, did)
    if d is None or d.company_id != _company(request, db).id:
        raise HTTPException(404)
    return d


def _url(folder: DocFolder | None) -> str:
    return f"/dokumenty?f={folder.id}" if folder else "/dokumenty"


def _contractor(db: Session, request: Request, cid) -> Contractor | None:
    return _m()._own(db, request, Contractor, cid) if cid else None


def _contract(db: Session, request: Request, rid, contractor: Contractor | None) -> RecurringInvoice | None:
    r = _m()._own(db, request, RecurringInvoice, rid) if rid else None
    if r is not None and contractor is not None and r.contractor_id not in (None, contractor.id):
        return None
    return r


@router.get("/dokumenty")
def docs_page(request: Request, f: str = "", q: str = "", kosz: int = 0, db: Session = Depends(get_db)):
    company = _company(request, db)
    folder = _folder(db, request, f)
    trash = bool(kosz)
    subfolders = [] if (trash or q.strip()) else list(db.scalars(
        select(DocFolder).where(DocFolder.company_id == company.id,
                                DocFolder.parent_id.is_(None) if folder is None else DocFolder.parent_id == folder.id)))
    subfolders.sort(key=lambda x: fold(x.name))
    counts = {}
    for sf in subfolders:
        counts[sf.id] = len(db.scalars(select(Document.id).where(Document.folder_id == sf.id,
                                                                 Document.deleted_at.is_(None))).all())
    docs = list_documents(db, company.id, folder.id if folder else None, q, trash)
    paths = dict((x.id, p) for x, p in all_folders(db, company.id))
    in_trash = db.scalar(select(Document.id).where(Document.company_id == company.id,
                                                   Document.deleted_at.is_not(None)).limit(1)) is not None
    return _m().render(request, db, "dokumenty.html", folder=folder, crumbs=folder_path(db, folder), subfolders=subfolders,
                       counts=counts, docs=docs, q=q.strip(), trash=trash, folder_paths=paths, in_trash=in_trash,
                       contractors=_m()._contractors(db, company.id), TRASH_DAYS=TRASH_DAYS,
                       is_owner=_role(request) == "wlasciciel", purge_on=lambda d: d.deleted_at + dt.timedelta(days=TRASH_DAYS))


@router.post("/dokumenty/foldery")
async def folder_add(request: Request, db: Session = Depends(get_db)):
    form = await request.form()
    company = _company(request, db)
    parent = _folder(db, request, form.get("parent"))
    try:
        f = make_folder(db, company.id, form.get("name") or "", parent, _actor(request))
    except ValueError as e:
        _flash(request, str(e))
        return _go(_url(parent))
    audit(db, _actor(request), "document.folder_add", f"Dokumenty: nowy folder „{f.name}”",
          company_id=company.id, entity="doc_folder", entity_id=f.id)
    db.commit()
    return _go(_url(f))


@router.post("/dokumenty/foldery/{fid}/nazwa")
async def folder_rename(fid: int, request: Request, db: Session = Depends(get_db)):
    form = await request.form()
    f = _folder(db, request, fid)
    name = clean_name(form.get("name") or "")
    if not name:
        _flash(request, "Podaj nazwę folderu.")
    elif _sibling_named(db, f.company_id, f.parent_id, name, skip=f.id):
        _flash(request, f"Folder „{name}” już tu jest.")
    elif name != f.name:
        audit(db, _actor(request), "document.folder_rename", f"Dokumenty: folder „{f.name}” → „{name}”",
              company_id=f.company_id, entity="doc_folder", entity_id=f.id)
        f.name = name
        db.commit()
        _flash(request, "Zmieniono nazwę folderu.")
    return _go(_url(f))


@router.post("/dokumenty/foldery/{fid}/usun")
def folder_delete(fid: int, request: Request, db: Session = Depends(get_db)):
    f = _folder(db, request, fid)
    parent = db.get(DocFolder, f.parent_id) if f.parent_id else None
    if not folder_empty(db, f):
        _flash(request, "Folder nie jest pusty. Najpierw przenieś albo usuń pliki i podfoldery.")
        return _go(_url(f))
    for d in db.scalars(select(Document).where(Document.folder_id == f.id)):
        d.folder_id = None  # pliki z kosza wroca do folderu glownego
    audit(db, _actor(request), "document.folder_delete", f"Dokumenty: usunięto pusty folder „{f.name}”",
          company_id=f.company_id, entity="doc_folder", entity_id=f.id)
    db.delete(f)
    db.commit()
    _flash(request, f"Usunięto folder „{f.name}”.")
    return _go(_url(parent))


@router.post("/dokumenty/pliki")
async def docs_upload(request: Request, db: Session = Depends(get_db)):
    """Kilka plikow naraz do folderu, do 25 MB kazdy; ponad limit miejsca planu pliki sa pomijane."""
    form = await request.form()
    company = _company(request, db)
    folder = _folder(db, request, form.get("folder"))
    contractor = _contractor(db, request, form.get("contractor_id"))
    back = form.get("back") or ""
    back = back if back.startswith(("/dokumenty", "/kontrahenci/")) else _url(folder)
    title = (form.get("title") or "").strip()[:200]
    added, skipped, full = 0, [], []
    space = quota.room(db, company.id)
    for up in form.getlist("files"):
        if not getattr(up, "filename", None):
            continue
        raw = await up.read()
        name = os.path.basename(up.filename.replace("\\", "/"))[:200] or "plik"
        if not raw or len(raw) > MAX_FILE:
            skipped.append(name)
            continue
        if space is not None and len(raw) > space:
            full.append(name)
            continue
        if space is not None:
            space -= len(raw)
        d = Document(company_id=company.id, folder_id=folder.id if folder else None,
                     contractor_id=contractor.id if contractor else None, title=title or name, filename=name,
                     content_type=content_type(raw, up.content_type), size=len(raw), data=raw,
                     added_by=str(request.session.get("user", ""))[:100])
        db.add(d)
        added += 1
    if added:
        where = f"folder „{folder.name}”" if folder else "folder główny"
        audit(db, _actor(request), "document.add", f"Dokumenty: dodano {added} plik(i) ({where})"
              + (f", kontrahent {contractor.name}" if contractor else ""), company_id=company.id,
              entity="contractor" if contractor else "doc_folder",
              entity_id=contractor.id if contractor else (folder.id if folder else None))
        db.commit()
    msg = f"Dodano plików: {added}." if added else "Nie wybrano pliku."
    if skipped:
        msg += " Pominięte (puste albo ponad 25 MB): " + ", ".join(skipped)
    if full:
        msg += " " + quota.FULL_MSG.format(names=", ".join(full))
    _flash(request, msg)
    return _go(back)


@router.post("/dokumenty/zaznaczone")
async def docs_bulk(request: Request, db: Session = Depends(get_db)):
    """Zaznaczone pliki: przenies do folderu albo do kosza."""
    form = await request.form()
    company = _company(request, db)
    back = form.get("back") or "/dokumenty"
    back = back if back.startswith("/dokumenty") else "/dokumenty"
    ids = [int(x) for x in form.getlist("ids") if str(x).isdigit()]
    docs = [d for d in db.scalars(select(Document).where(Document.id.in_(ids))) if d.company_id == company.id]
    action = form.get("action")
    if not docs:
        _flash(request, "Zaznacz pliki.")
        return _go(back)
    if action == "przenies":
        target = _folder(db, request, form.get("target"))
        for d in docs:
            d.folder_id = target.id if target else None
            d.updated_at = now()
        where = f"„{target.name}”" if target else "folderu głównego"
        audit(db, _actor(request), "document.move", f"Dokumenty: przeniesiono {len(docs)} plik(i) do {where}",
              company_id=company.id, entity="doc_folder", entity_id=target.id if target else None)
        _flash(request, f"Przeniesiono plików: {len(docs)}.")
    elif action == "usun":
        for d in docs:
            if d.deleted_at is None:
                d.deleted_at, d.deleted_by = now(), str(request.session.get("user", ""))[:100]
                audit(db, _actor(request), "document.trash", f"Dokumenty: do kosza „{d.title}” ({d.filename})",
                      company_id=company.id, entity="document", entity_id=d.id)
        _flash(request, f"Do kosza: {len(docs)}. Przez {TRASH_DAYS} dni przywrócisz je z kosza.")
    else:
        raise HTTPException(400)
    db.commit()
    return _go(back)


@router.get("/dokumenty/{did}")
def doc_card(did: int, request: Request, db: Session = Depends(get_db)):
    d = _doc(db, request, did)
    company = _company(request, db)
    contracts = list(db.scalars(select(RecurringInvoice).where(RecurringInvoice.company_id == company.id)
                                .order_by(RecurringInvoice.name)))
    return _m().render(request, db, "dokument.html", d=d, crumbs=folder_path(db, d.folder),
                       folders=all_folders(db, company.id), contractors=_m()._contractors(db, company.id),
                       contracts=contracts, contract=db.get(RecurringInvoice, d.recurring_id) if d.recurring_id else None,
                       preview=d.content_type in INLINE and d.deleted_at is None, image=d.content_type in IMAGES,
                       is_owner=_role(request) == "wlasciciel", TRASH_DAYS=TRASH_DAYS,
                       history=list(db.scalars(select(AuditLog).where(AuditLog.entity == "document", AuditLog.entity_id == d.id,
                                                                      AuditLog.company_id == d.company_id)
                                               .order_by(AuditLog.id.desc()).limit(30))))


@router.get("/dokumenty/{did}/plik")
def doc_file(did: int, request: Request, pobierz: int = 0, db: Session = Depends(get_db)):
    d = _doc(db, request, did)
    inline = d.content_type in INLINE and not pobierz
    ctype = d.content_type if d.content_type in INLINE else "application/octet-stream"
    safe = "".join(ch if ch.isascii() and ch.isprintable() and ch not in '"\\' else "_" for ch in d.filename) or "plik"
    disp = f"{'inline' if inline else 'attachment'}; filename=\"{safe}\"; filename*=UTF-8''{quote(d.filename)}"
    # Podglad w ramce na karcie dokumentu (tylko ta sama strona). PDF bez "sandbox", bo przegladarka nie pokaze go
    # wtedy w ramce (tak samo jak skany kosztow); PDF dostaje podglad tylko po sygnaturze %PDF (content_type()).
    headers = {"Content-Disposition": disp, "X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store",
               "X-Frame-Options": "SAMEORIGIN", "Content-Security-Policy": "frame-ancestors 'self'"}
    if ctype != "application/pdf":
        headers["Content-Security-Policy"] = "sandbox; frame-ancestors 'self'"
    return Response(d.data, media_type=ctype, headers=headers)


@router.post("/dokumenty/{did}")
async def doc_save(did: int, request: Request, db: Session = Depends(get_db)):
    form = await request.form()
    d = _doc(db, request, did)
    if d.deleted_at is not None:
        _flash(request, "Plik jest w koszu. Najpierw go przywróć.")
        return _go(f"/dokumenty/{d.id}")
    folder = _folder(db, request, form.get("folder"))
    contractor = _contractor(db, request, form.get("contractor_id"))
    contract = _contract(db, request, form.get("recurring_id"), contractor)
    new = {"title": (form.get("title") or "").strip()[:200] or d.filename, "folder_id": folder.id if folder else None,
           "contractor_id": contractor.id if contractor else None, "recurring_id": contract.id if contract else None,
           "note": (form.get("note") or "").strip()[:4000]}
    labels = {"title": "nazwa", "folder_id": "folder", "contractor_id": "kontrahent", "recurring_id": "umowa",
              "note": "opis"}
    changed = [labels[k] for k, v in new.items() if getattr(d, k) != v]
    if changed:
        for k, v in new.items():
            setattr(d, k, v)
        d.updated_at = now()
        audit(db, _actor(request), "document.update", f"Dokumenty: „{d.title}”: zmieniono {', '.join(changed)}",
              company_id=d.company_id, entity="document", entity_id=d.id)
        db.commit()
        _flash(request, "Zapisano.")
    return _go(f"/dokumenty/{d.id}")


@router.post("/dokumenty/{did}/usun")
def doc_trash(did: int, request: Request, db: Session = Depends(get_db)):
    d = _doc(db, request, did)
    if d.deleted_at is None:
        d.deleted_at, d.deleted_by = now(), str(request.session.get("user", ""))[:100]
        audit(db, _actor(request), "document.trash", f"Dokumenty: do kosza „{d.title}” ({d.filename})",
              company_id=d.company_id, entity="document", entity_id=d.id)
        db.commit()
    _flash(request, f"Plik „{d.title}” jest w koszu. Przez {TRASH_DAYS} dni przywrócisz go jednym kliknięciem.")
    return _go(_url(d.folder))


@router.post("/dokumenty/{did}/przywroc")
def doc_restore(did: int, request: Request, db: Session = Depends(get_db)):
    d = _doc(db, request, did)
    if d.deleted_at is not None:
        d.deleted_at, d.deleted_by = None, ""
        audit(db, _actor(request), "document.restore", f"Dokumenty: przywrócono z kosza „{d.title}”",
              company_id=d.company_id, entity="document", entity_id=d.id)
        db.commit()
    _flash(request, f"Przywrócono „{d.title}”.")
    return _go(_url(d.folder))


@router.post("/dokumenty/{did}/usun-na-zawsze")
def doc_purge(did: int, request: Request, db: Session = Depends(get_db)):
    d = _doc(db, request, did)
    if _role(request) != "wlasciciel":
        raise HTTPException(403, "Na stałe usuwa tylko właściciel.")
    if d.deleted_at is None:
        _flash(request, "Najpierw przenieś plik do kosza.")
        return _go(f"/dokumenty/{d.id}")
    audit(db, _actor(request), "document.purge", f"Dokumenty: usunięto na stałe „{d.title}” ({d.filename})",
          company_id=d.company_id, entity="document", entity_id=d.id)
    db.delete(d)
    db.commit()
    _flash(request, "Plik usunięty na stałe.")
    return _go("/dokumenty?kosz=1")


@router.post("/dokumenty/kosz/oproznij")
def trash_empty(request: Request, db: Session = Depends(get_db)):
    if _role(request) != "wlasciciel":
        raise HTTPException(403, "Kosz opróżnia tylko właściciel.")
    company = _company(request, db)
    rows = db.scalars(select(Document).where(Document.company_id == company.id, Document.deleted_at.is_not(None))).all()
    for d in rows:
        db.delete(d)
    if rows:
        audit(db, _actor(request), "document.purge", f"Dokumenty: opróżniono kosz ({len(rows)} plik(i))",
              company_id=company.id)
    db.commit()
    _flash(request, f"Usunięto na stałe: {len(rows)}.")
    return _go("/dokumenty?kosz=1")


def local(at: dt.datetime | None) -> str:
    return f"{clock.to_local(at):%d.%m.%Y %H:%M}" if at else ""
