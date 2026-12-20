#!/usr/bin/env bash
set -euo pipefail

python scripts/validate_data.py
python scripts/generate_index.py
python scripts/smoke_test_frontend.py

if [[ ${1:-} == --tests ]]; then
  python -m unittest discover -s tests -p 'test_*.py'
  node --test tests/frontend.test.js
fi
