#!/usr/bin/env bash
set -euo pipefail

# Hard Kernel (KrnlBLOOD) architectural enforcement gate.
# Fails compilation/build immediately if any Krnl architectural constraint is violated.
python3 scripts/check_blood_architecture.py --report .blood-architecture-report.json

blood check "$@"
blood lint "$@"
