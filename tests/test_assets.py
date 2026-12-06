"""Le site doit fonctionner sans Internet : aucun fichier chargé depuis un service tiers."""
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
TEMPLATES = ROOT / "app" / "web" / "templates"
CSS = ROOT / "app" / "web" / "static" / "css" / "app.css"
HTMX = ROOT / "app" / "web" / "static" / "js" / "htmx.min.js"

PAGES = ["/", "/courses", "/courses?mode=shop", "/bibliotheque", "/ponctuelles", "/parametres"]
# src="…", href="…", action="…", hx-get/hx-post="…" qui pointent vers un autre serveur
EXTERNAL = re.compile(r'''(?:src|href|action|hx-(?:get|post))\s*=\s*["'](?:https?:)?//''', re.I)


@pytest.mark.parametrize("path", PAGES)
def test_pages_load_nothing_from_other_servers(client, path):
    page = client.get(path).text
    assert not EXTERNAL.search(page)
    assert "cdn." not in page and "unpkg" not in page and "jsdelivr" not in page


def test_no_template_mentions_an_external_url():
    # Couvre aussi les fragments HTMX et la fiche, que les pages ci-dessus n'affichent pas toutes.
    for template in TEMPLATES.glob("*.html"):
        assert not re.search(r"https?://", template.read_text(encoding="utf-8")), template.name


def test_pages_reference_the_local_files_with_a_version(client):
    page = client.get("/").text
    assert re.search(r'href="/static/css/app\.css\?v=\d+"', page)
    assert re.search(r'src="/static/js/htmx\.min\.js\?v=\d+" defer', page)


def test_local_css_is_served(client):
    r = client.get("/static/css/app.css")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/css")
    assert ".btn" in r.text and "data-theme" in r.text      # DaisyUI et ses deux thèmes
    assert len(r.content) < 300_000                          # compilé, pas la version complète


def test_local_htmx_is_served(client):
    r = client.get("/static/js/htmx.min.js")
    assert r.status_code == 200 and "javascript" in r.headers["content-type"]
    assert "htmx" in r.text


def test_compiled_css_covers_the_dark_theme(client):
    css = client.get("/static/css/app.css").text
    assert 'data-theme=dark' in css.replace('"', "") or "data-theme=dark" in css


@pytest.mark.skipif(
    not (ROOT / "node_modules" / ".bin" / "tailwindcss").exists() or shutil.which("node") is None,
    reason="Node et node_modules absents : lancer scripts/build_assets.sh pour activer ce test",
)
def test_committed_css_is_up_to_date(tmp_path):
    """Si un template a changé sans recompiler, ce test échoue : relancer scripts/build_assets.sh."""
    out = tmp_path / "app.css"
    subprocess.run(
        [str(ROOT / "node_modules" / ".bin" / "tailwindcss"), "-c", "tailwind.config.js",
         "-i", "assets/input.css", "-o", str(out), "--minify"],
        cwd=ROOT, check=True, capture_output=True, timeout=120,
    )
    assert out.read_bytes() == CSS.read_bytes(), (
        "app.css n'est plus à jour par rapport aux templates : lancez scripts/build_assets.sh"
    )


def test_committed_htmx_matches_the_pinned_package():
    package = ROOT / "node_modules" / "htmx.org" / "dist" / "htmx.min.js"
    if not package.exists():
        pytest.skip("node_modules absent")
    assert HTMX.read_bytes() == package.read_bytes()
