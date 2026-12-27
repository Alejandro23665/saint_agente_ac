#!/bin/bash
set -euo pipefail

export AUTHENTICATION_API_KEY="$EVOLUTION_API_KEY"
export SERVER_URL="http://${RENDER_SERVICE_NAME}-discovery:${SERVER_PORT}"
export CACHE_REDIS_URI="${CACHE_REDIS_URI%/}/1"
db_password=$(node -p 'encodeURIComponent(process.env.EVOLUTION_DB_PASSWORD)')
export DATABASE_CONNECTION_URI="postgresql://evolution:${db_password}@${DATABASE_HOSTPORT}/evolution"

# The databases may still be initializing during the first Blueprint deployment.
for attempt in {1..45}; do
    if /bin/bash -ec '. ./Docker/scripts/deploy_database.sh'; then
        exec npm run start:prod
    fi
    if [ "$attempt" -lt 45 ]; then
        sleep 4
    fi
done
exit 1
