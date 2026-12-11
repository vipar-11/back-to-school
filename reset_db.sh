#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

DB_FILE="./data/classhub.db"
UPLOAD_DIR="./uploads"

# Read configured paths from config.ini if present
if [ -f "config.ini" ]; then
  CFG_DB=$(awk -F'=' '/^database_url/{gsub(/^[ \t]+|[ \t]+$/, "", $2); print $2}' config.ini | tail -n1)
  CFG_UP=$(awk -F'=' '/^upload_dir/{gsub(/^[ \t]+|[ \t]+$/, "", $2); print $2}' config.ini | tail -n1)
  if [[ "$CFG_DB" == sqlite:///* ]]; then
    DB_FILE="${CFG_DB#sqlite:///}"
  fi
  if [ -n "$CFG_UP" ]; then
    UPLOAD_DIR="$CFG_UP"
  fi
fi

if [[ "${1:-}" != "-y" && "${1:-}" != "--yes" ]]; then
  echo "This will delete:"
  echo "  - Database: $DB_FILE"
  echo "  - Uploads:  $UPLOAD_DIR/*"
  echo "(data/fake-artifacts/ will NOT be touched.)"
  read -r -p "Continue? [y/N] " reply
  if [[ ! "$reply" =~ ^[Yy]$ ]]; then
    echo "Cancelled."
    exit 0
  fi
fi

rm -f "$DB_FILE" "${DB_FILE}-wal" "${DB_FILE}-shm" "${DB_FILE}-journal"
if [ -d "$UPLOAD_DIR" ]; then
  rm -rf "${UPLOAD_DIR:?}"/*
fi

echo "Local database and uploads cleared. Run ./start.sh to start fresh."
