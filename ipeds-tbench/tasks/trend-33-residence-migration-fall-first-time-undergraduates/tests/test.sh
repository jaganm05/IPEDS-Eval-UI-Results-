#!/bin/sh
set -eu

python3 /tests/grade.py \
  --expected /tests/expected.json \
  --answer /logs/artifacts/answer.jsonl \
  --reward /logs/verifier/reward.txt \
  --report /logs/verifier/grade.json
