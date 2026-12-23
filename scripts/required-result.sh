#!/usr/bin/env bash
set -euo pipefail
backend=${1:-missing}
frontend=${2:-missing}
echo "backend: $backend"
echo "frontend: $frontend"
[[ "$backend" == success && "$frontend" == success ]]
