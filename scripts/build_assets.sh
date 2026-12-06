#!/usr/bin/env sh
# Régénère app/web/static/css/app.css et app/web/static/js/htmx.min.js.
# À relancer après avoir modifié un template (nouvelle classe CSS). Nécessite Node.js.
# Dans Docker, la même compilation est refaite à chaque `docker compose build`.
set -eu
cd "$(dirname "$0")/.."
npm ci --no-audit --no-fund
npx tailwindcss -c tailwind.config.js -i assets/input.css -o app/web/static/css/app.css --minify
mkdir -p app/web/static/js
cp node_modules/htmx.org/dist/htmx.min.js app/web/static/js/htmx.min.js
echo "OK : $(wc -c < app/web/static/css/app.css) octets de CSS, $(wc -c < app/web/static/js/htmx.min.js) octets de HTMX"
