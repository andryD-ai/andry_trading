#!/usr/bin/env bash
# ==============================================================================
# Production Deployment Script for Trading-Warning Platform
# ==============================================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$PROJECT_ROOT"

echo "=========================================================="
echo " Starting Trading-Warning Production Deployment"
echo " Time: $(date -u +"%Y-%m-%d %H:%M:%SZ")"
echo "=========================================================="

# Check for production env file in env/ or root
if [ -f "env/.env.pro" ]; then
    export PROD_ENV_FILE="env/.env.pro"
elif [ -f ".env.pro" ]; then
    export PROD_ENV_FILE=".env.pro"
elif [ -f "env/.env.production" ]; then
    export PROD_ENV_FILE="env/.env.production"
elif [ -f ".env.production" ]; then
    export PROD_ENV_FILE=".env.production"
elif [ -f "env/.env" ]; then
    export PROD_ENV_FILE="env/.env"
elif [ -f ".env" ]; then
    export PROD_ENV_FILE=".env"
else
    echo "WARNING: Production env file not found in env/.env.pro! Creating from env/.env.pro.example..."
    mkdir -p env
    if [ -f "env/.env.pro.example" ]; then
        cp env/.env.pro.example env/.env.pro
    else
        cp env/.env.example env/.env.pro
    fi
    export PROD_ENV_FILE="env/.env.pro"
    echo "Please configure env/.env.pro with real production credentials before deploying."
fi

# Pull latest commits if in git repo
if [ -d ".git" ]; then
    CURRENT_BRANCH=$(git rev-parse --abbrev-ref HEAD)
    echo "Current branch: $CURRENT_BRANCH"
    echo "Pulling latest changes from remote..."
    git pull origin "$CURRENT_BRANCH" || echo "Git pull skipped (working offline or detached)"
fi

# Validate docker configuration
echo "Validating docker compose production configuration..."
docker compose -f docker-compose.prod.yml config > /dev/null
echo "Docker compose configuration is valid."

# Build and restart containers gracefully
echo "Building and updating production containers..."
docker compose -f docker-compose.prod.yml up -d --build --remove-orphans

# Healthcheck loop
echo "Waiting for API service to become healthy..."
MAX_RETRIES=12
RETRY_INTERVAL=5
HEALTHY=0

for i in $(seq 1 $MAX_RETRIES); do
    if curl -s -f http://localhost:8000/health > /dev/null 2>&1; then
        echo "Healthcheck PASSED on attempt $i!"
        HEALTHY=1
        break
    else
        echo "Attempt $i/$MAX_RETRIES: API not ready yet. Waiting ${RETRY_INTERVAL}s..."
        sleep $RETRY_INTERVAL
    fi
done

if [ $HEALTHY -eq 1 ]; then
    echo "=========================================================="
    echo " DEPLOYMENT SUCCESSFUL!"
    echo " Application is running and healthy."
    echo "=========================================================="
    exit 0
else
    echo "ERROR: Healthcheck failed after $MAX_RETRIES attempts."
    docker compose -f docker-compose.prod.yml logs --tail 50 api
    exit 1
fi
