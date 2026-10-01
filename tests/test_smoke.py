from datetime import date

import pytest

from app.ui_format import format_date_fr, format_date_short_fr


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


@pytest.mark.parametrize("path", ["/", "/courses", "/bibliotheque", "/ponctuelles", "/parametres"])
def test_pages_render_in_french(client, path):
    r = client.get(path)
    assert r.status_code == 200
    assert 'lang="fr"' in r.text
    assert "TaskKeeper" in r.text


def test_format_date_fr():
    assert format_date_fr(date(2026, 11, 28)) == "samedi 28 novembre 2026"
    assert format_date_short_fr(date(2026, 11, 28)) == "sam. 28 nov."
