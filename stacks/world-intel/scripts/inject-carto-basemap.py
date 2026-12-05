#!/usr/bin/env python3
"""Patch world-intel dashboard to inject CARTO basemap API key at serve time."""
from pathlib import Path

ROOT = Path("/app/src/src/world_intel_mcp/dashboard")
app_path = ROOT / "app.py"
html_path = ROOT / "index.html"

OLD_INDEX = """async def index(request):
    \"\"\"Serve the dashboard HTML page (reloads on each request during dev).\"\"\"
    html_path = Path(__file__).parent / "index.html"
    return HTMLResponse(html_path.read_text())"""

NEW_INDEX = """async def index(request):
    \"\"\"Serve the dashboard HTML page (reloads on each request during dev).\"\"\"
    html_path = Path(__file__).parent / "index.html"
    html = html_path.read_text()
    carto_key = os.environ.get("CARTO_API_KEY", "").strip()
    if carto_key:
        html = html.replace("__CARTO_API_KEY__", carto_key)
    else:
        html = html.replace("?key=__CARTO_API_KEY__", "")
    return HTMLResponse(html)"""

OLD_TILE = (
    "L.tileLayer('https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png', "
    "{ maxZoom: 18 }).addTo(map);"
)
NEW_TILE = (
    "L.tileLayer('https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png"
    "?key=__CARTO_API_KEY__', { maxZoom: 18, subdomains: 'abcd' }).addTo(map);"
)

app_text = app_path.read_text()
if OLD_INDEX not in app_text:
    raise SystemExit("app.py index handler already patched or upstream changed")
if not app_text.startswith('"""World Intelligence Dashboard'):
    raise SystemExit("unexpected app.py layout")
if "\nimport os\n" not in app_text.split("load_dotenv", 1)[0]:
    app_text = app_text.replace("import logging\n", "import logging\nimport os\n", 1)
app_text = app_text.replace(OLD_INDEX, NEW_INDEX)
app_path.write_text(app_text)

html_text = html_path.read_text()
if OLD_TILE not in html_text:
    raise SystemExit("index.html tile layer already patched or upstream changed")
html_path.write_text(html_text.replace(OLD_TILE, NEW_TILE))

print("CARTO basemap patch applied")
