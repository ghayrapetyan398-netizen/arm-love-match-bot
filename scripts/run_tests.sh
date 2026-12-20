#!/usr/bin/env bash
# Runs the test-suite against a real PostgreSQL (TEST_DATABASE_URL).
set -euo pipefail
cd "$(dirname "$0")/.."
export TEST_DATABASE_URL="${TEST_DATABASE_URL:-postgresql://dating:dating@localhost:5440/dating_test}"
exec .venv/bin/pytest -q "$@"
