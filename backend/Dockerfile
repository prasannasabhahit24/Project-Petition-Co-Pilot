FROM python:3.13-slim

# Pango/HarfBuzz for WeasyPrint, Noto fonts so Kannada / Hindi / Tamil / Telugu shape correctly in PDFs.
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 libffi8 shared-mime-info \
      fonts-noto-core fonts-noto-ui-core \
 && fc-cache -f \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY tests ./tests

# Run as an unprivileged user (public hosting). No API key is needed: without OPENAI_API_KEY the app runs locally.
RUN useradd --create-home --uid 10001 app && chown -R app /srv
USER app

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
EXPOSE 8000
# Only nginx (the frontend container) talks to this port; it is not published by docker-compose.yml.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
