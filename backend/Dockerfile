FROM python:3.13-slim

# Pango/HarfBuzz for WeasyPrint, Noto fonts so Kannada / Hindi / Tamil / Telugu shape correctly in PDFs.
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 libffi8 shared-mime-info \
      fonts-noto-core fonts-noto-ui-core \
 && fc-cache -f \
 && rm -rf /var/lib/apt/lists/*

# Run as an unprivileged user (public hosting). No API key is needed: without OPENAI_API_KEY the app runs locally.
RUN useradd --create-home --uid 10001 app

WORKDIR /srv
COPY requirements.txt requirements-voice.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# Spoken-language detection for the microphone (local Whisper, no API key; see app/voice.py).
# --build-arg VOICE_LID=0 builds a smaller image without it: the language then comes from the selector and the
# transcript only. The model is downloaded at build time so the running container needs no network for it; if
# that download fails the build still succeeds and the model is fetched on first use.
ARG VOICE_LID=1
ARG VOICE_LID_MODEL=base
ENV VOICE_LID=${VOICE_LID} VOICE_LID_MODEL=${VOICE_LID_MODEL} VOICE_LID_MODEL_DIR=/srv/models
# /srv/data holds the saved petitions (SQLite); docker-compose.yml mounts a named volume there so they survive
# rebuilds and restarts. Created here, owned by the app user, so a new volume starts with the right owner.
ENV PETITION_DB=/srv/data/petitions.db
RUN mkdir -p /srv/models /srv/data && chown app /srv/models /srv/data \
 && if [ "$VOICE_LID" = "1" ]; then \
      pip install --no-cache-dir -r requirements-voice.txt \
      && (runuser -u app -- python -c "from faster_whisper import WhisperModel; WhisperModel('${VOICE_LID_MODEL}', device='cpu', compute_type='int8', download_root='/srv/models')" \
          || echo "voice model not downloaded at build time; it will be fetched on first use"); \
    fi

COPY --chown=app app ./app
COPY --chown=app tests ./tests
# Starts as root only to give the app user its database folder (a platform disk may be mounted root-owned), then
# runs the app as "app" (see docker-entrypoint.sh). The CR strip guards against Windows line endings.
COPY docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh
RUN sed -i 's/$//' /usr/local/bin/docker-entrypoint.sh && chmod 755 /usr/local/bin/docker-entrypoint.sh

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
EXPOSE 8000
# Port 8000 (docker compose: only nginx talks to it), or $PORT where the platform sets one (Render).
ENTRYPOINT ["docker-entrypoint.sh"]
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips '*'"]
