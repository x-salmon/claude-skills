"""Loaded by pytest before the test modules: cap OpenBLAS threads before numpy is imported, the same
way scripts/meshutil.py does, so the suite and the scripts it starts run on a busy machine."""

import os

for _var in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS"):
    os.environ.setdefault(_var, "4")
