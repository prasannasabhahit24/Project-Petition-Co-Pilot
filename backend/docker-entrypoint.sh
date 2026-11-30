#!/bin/sh
# Start-up of the backend container. The app itself always runs as the unprivileged user "app".
#
# A hosting platform's persistent disk (Render, for example) can be mounted owned by root, and then the app user
# could not create the saved-petitions database on it ("unable to open database file"). So when the container
# starts as root, the database folder is first given to the app user, and the app is then started as that user.
set -e
if [ "$(id -u)" = "0" ]; then
    if [ -n "${PETITION_DB:-}" ]; then
        dir=$(dirname "$PETITION_DB")
        mkdir -p "$dir"
        chown app "$dir" 2>/dev/null || echo "warning: could not give $dir to the app user; saving may fail" >&2
    fi
    # setpriv replaces itself with the app (no root process stays behind; stop signals reach the app directly).
    # It keeps root's environment, so the app user's own home is set first (the voice model cache lives there).
    export HOME=/home/app USER=app LOGNAME=app
    exec setpriv --reuid=app --regid=app --init-groups -- "$@"
fi
exec "$@"
