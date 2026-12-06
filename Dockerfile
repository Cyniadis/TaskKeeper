# --- Étape 1 : compilation du CSS (Tailwind + DaisyUI) et copie de HTMX ---------------------
# Node n'existe que dans cette étape : l'image finale ci-dessous reste 100 % Python.
FROM node:22-slim AS assets
WORKDIR /build
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY tailwind.config.js ./
COPY assets ./assets
COPY app/web/templates ./app/web/templates
RUN mkdir /out \
 && npx tailwindcss -c tailwind.config.js -i assets/input.css -o /out/app.css --minify \
 && cp node_modules/htmx.org/dist/htmx.min.js /out/htmx.min.js

# --- Étape 2 : l'application ------------------------------------------------------------------
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TASKKEEPER_DB_PATH=/data/taskkeeper.db

WORKDIR /srv

COPY pyproject.toml ./
COPY app ./app
COPY scripts ./scripts
# CSS et HTMX fraîchement compilés : ils remplacent ceux du dépôt, qui ne peuvent donc jamais
# être périmés dans l'image.
COPY --from=assets /out/app.css ./app/web/static/css/app.css
COPY --from=assets /out/htmx.min.js ./app/web/static/js/htmx.min.js
RUN pip install --no-cache-dir .

VOLUME ["/data"]
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=3s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health')" || exit 1

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
