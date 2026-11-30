# Deploying Petition Co-Pilot online

One small Linux server runs the existing Docker setup, with [Caddy](https://caddyserver.com) in front for HTTPS
and a password. Frontend, backend, PWA and database all run on it; nothing else is needed.

```
Internet ──HTTPS──▶ Caddy  (ports 80 / 443: automatic Let's Encrypt certificate, password for the whole site)
                      └─▶ frontend  (nginx: the React build, PWA files, /api proxy)      not published
                            └─▶ backend  (FastAPI, Whisper voice check, PDF engine)       not published
                                  └─▶ SQLite database in the Docker volume "petitions"
```

**Why a server and not a free "push to deploy" platform:** the backend needs about 1.5–2 GB of RAM (the local
Whisper voice model and the PDF engine) and a disk that survives redeploys (the saved petitions). Free web-service
tiers typically have 512 MB of RAM and no persistent disk, so petitions would be lost on every redeploy.

## What you need

| | |
|---|---|
| **A Linux server** | 2 GB RAM minimum, **4 GB recommended**; x86-64 or ARM64; ~10 GB disk; Ubuntu 24.04 or similar. Any provider works: a small VPS (a few dollars a month), or Oracle Cloud's Always Free ARM instance (free, but capacity is often unavailable and its limits were recently reduced: check the current terms). |
| **A domain name** pointing to it | Your own domain/subdomain, or a free one such as DuckDNS (`yourname.duckdns.org`). Let's Encrypt needs a real name, not just an IP address. |
| **Ports 80 and 443 open** | In the provider's firewall / security list **and** the server's own firewall. |

## Steps

These need your accounts and run on your server, so they are done by you.

1. **Create the server** with your provider and note its public IP address.

2. **Point the domain at it:** an `A` record (DuckDNS: put the IP in the "current ip" field) for e.g.
   `petition.example.org` → the server's IP. Check: `ping petition.example.org` shows that IP.

3. **Install Docker** on the server (official script):
   ```bash
   curl -fsSL https://get.docker.com | sudo sh
   sudo usermod -aG docker $USER   # then log out and in again
   ```
   Open the ports if the OS firewall is on (Ubuntu with ufw: `sudo ufw allow 80,443/tcp && sudo ufw allow 443/udp`).
   Oracle Cloud also needs ingress rules for 80/443 in the VCN security list, and its images block them in iptables.

4. **Get the code:**
   ```bash
   git clone https://github.com/prasannasabhahit24/Project-Petition-Co-Pilot.git
   cd Project-Petition-Co-Pilot
   ```

5. **Create the configuration** (it stays on the server; `.env` is never committed):
   ```bash
   cp .env.example .env
   chmod 600 .env
   docker run --rm caddy:2.10.2-alpine caddy hash-password    # type the password twice; prints $2a$14$...
   nano .env
   ```
   Set at least:
   ```ini
   SITE_ADDRESS=petition.example.org
   BASIC_AUTH_USER=writer
   BASIC_AUTH_HASH='$2a$14$...the printed hash...'   # keep the SINGLE quotes: the $ signs must stay as they are
   ```
   Optional: `OPENAI_API_KEY=` for AI extraction and translation. Without it the app runs fully in local mode.
   With it, the citizen's words are sent to OpenAI; tell users so.

6. **Start it:**
   ```bash
   docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build
   ```
   The first build takes several minutes (it downloads the voice model). Compose refuses to start without
   `SITE_ADDRESS`, `BASIC_AUTH_USER` and `BASIC_AUTH_HASH`, so the site never goes online without its password.
   Watch the certificate being issued: `docker compose -f docker-compose.yml -f docker-compose.prod.yml logs -f caddy`.

7. **Check it:** open `https://petition.example.org`, log in, and go through the checklist below.

## After deploying: checklist

- [ ] `http://` redirects to `https://`, and the browser shows a valid certificate (padlock).
- [ ] Without the password: the browser asks for it; a wrong password is refused.
- [ ] `https://…/api/health` (after logging in) shows `"voice_language_check": {"available": true, ...}`.
- [ ] Desktop Chrome: allow the microphone, speak a story in English, Hindi and Kannada; questions, read-back,
      confirmation and the review work; **Generate PDF** downloads a PDF with correct Kannada / Hindi text.
- [ ] A saved petition is still listed after `docker compose ... up -d --build` (a redeploy).
- [ ] Android Chrome: the same flow on a phone; **⬇ Install app** installs it; the app opens from the home screen
      (it may ask for the site password again), the microphone works in it, and the PDF downloads.
- [ ] After a new version is deployed, the open app shows the "Reload" banner, or runs the new version when reopened.

## Updating

```bash
git pull
docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build
```
The saved petitions (volume `petitions`) and the certificates (volume `caddy_data`) are kept.
**Never run `down -v`**: `-v` deletes the volumes, and with them every saved petition.

## Backups

The petitions are in `/srv/data/petitions.db` inside the backend container. A consistent copy, then onto the host:
```bash
C="docker compose -f docker-compose.yml -f docker-compose.prod.yml"
$C exec backend python -c "import sqlite3; s=sqlite3.connect('/srv/data/petitions.db'); d=sqlite3.connect('/srv/data/backup.db'); s.backup(d); d.close()"
$C cp backend:/srv/data/backup.db ./petitions-backup-$(date +%F).db
```
The backup holds personal details: keep it private and off public storage.

## Security: what this does and does not do

- **Does:** HTTPS everywhere (with HSTS); one password for the whole site (the saved petitions have no login of
  their own); only Caddy is reachable from the internet, while the backend and the database are not published;
  API responses are never cached; no secret is in the repository (`.env` is git-ignored); audio is never stored.
- **Does not:** separate users. Everyone with the password sees, opens and can delete **every** saved petition.
  Share it only with the petition writers who need it, change it when someone leaves (new hash in `.env`, then
  `up -d`), and do not post it publicly.
- Speech recognition is done by the browser's online speech service (Chrome / Edge), so the citizen's voice is
  processed by that service, as on any computer.
- This setup suits a **prototype / pilot**. It has not had a security review, so do not treat it as production-ready
  for real citizens' personal data without one, plus per-user accounts, audit logging and a data-retention policy.
