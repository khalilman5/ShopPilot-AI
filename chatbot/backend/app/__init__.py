"""Limit native thread pools before importing NumPy or FAISS on local machines."""
import os

# Small per-document searches do not benefit from large BLAS thread pools.
# Respect explicit overrides from the process environment.
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")
