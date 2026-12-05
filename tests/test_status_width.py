"""Kolumna Status w tabelach: domyslnie tylko tak szeroka, jak najdluzszy status; dzialanie bez zmian."""
from pathlib import Path

from test_recurring import _form

CSS = (Path(__file__).parent.parent / "app" / "static" / "app.css").read_text()


def test_status_column_default_width_rule():
    assert "td .picker-sm:has(> input.status-pick){min-width:calc(132px*var(--fs,1))}" in CSS
    assert ".picker-sm{min-width:150px}" in CSS  # inne male pola wyboru bez zmian


def test_contract_status_change_still_works(client):
    from app.db import SessionLocal
    from app.models import RecurringInvoice

    client.post("/umowy/nowa", data=_form())
    with SessionLocal() as db:
        rid = db.query(RecurringInvoice).one().id
    page = client.get("/umowy").text
    import re
    v = re.search(r"app\.css\?v=(\d+)", page)
    assert 'class="searchable status-pick' in page and v and int(v.group(1)) >= 68  # styl z wezsza kolumna Status
    r = client.post(f"/umowy/{rid}/status", data={"status": "accepted", "back": "/umowy"}, follow_redirects=False)
    assert r.status_code == 303
    with SessionLocal() as db:
        assert db.get(RecurringInvoice, rid).contract_status == "accepted"
