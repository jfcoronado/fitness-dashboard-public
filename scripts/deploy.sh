#!/usr/bin/env bash
# Push the code to the server and restart it. Usage: scripts/deploy.sh [ssh-host]
#
# The host defaults to "fitness" (an alias in ~/.ssh/config). The server's database and
# data/ are never overwritten; .env is copied only with --env (it holds real credentials).
set -euo pipefail

host="fitness"
copy_env=false
for arg in "$@"; do
  case "$arg" in
    --env) copy_env=true ;;
    *) host="$arg" ;;
  esac
done

app_dir=/srv/fitness-dashboard
cd "$(dirname "$0")/.."

rsync -rltz --omit-dir-times --delete \
  --exclude=.git/ --exclude=.venv/ --exclude=__pycache__/ --exclude='*.pyc' \
  --exclude=.env --exclude=db/fitness.db --exclude='db/fitness.db-*' --exclude=db/backups/ \
  --exclude=data/ --exclude=web/node_modules/ --exclude=web/dist/ \
  ./ "$host:$app_dir/"

if $copy_env; then
  rsync -a --chmod=F640 .env "$host:$app_dir/.env"
fi

# db/ and data/ belong to the containers (uid 10001), hence no owner/perm/dir-time syncing above.
# The containers run as uid 10001: it must be able to read .env and write db/ and data/.
ssh "$host" "cd $app_dir && sudo chown 10001:\$(id -gn) .env && sudo chmod 640 .env \
  && docker compose up -d --build --remove-orphans && docker image prune -f >/dev/null \
  && sleep 15 && docker compose ps --format '{{.Service}}: {{.Status}}'"
