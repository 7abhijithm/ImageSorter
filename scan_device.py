"""Device selection and retry logic, independent of optional AI libraries."""
from __future__ import annotations


def select_device(preference: str, cuda_available: bool) -> str:
    if preference not in ("auto", "cpu", "cuda"):
        raise ValueError("Unknown device preference.")
    if preference == "cuda" and not cuda_available:
        raise RuntimeError("CUDA is unavailable in this PyTorch environment. Choose CPU or install a compatible CUDA-enabled PyTorch.")
    return "cuda" if preference != "cpu" and cuda_available else "cpu"


def adaptive_batches(paths, batch_size, process, oom_error, recover, *, cuda):
    """Retry the same batch with fewer images on GPU memory exhaustion.

    The process callback must produce results without committing partial output.
    Only CUDA OOM is retried; all other errors propagate.
    """
    if batch_size < 1:
        raise ValueError("Batch size must be positive.")
    start = 0
    while start < len(paths):
        batch = paths[start:start + batch_size]
        failed = False
        try:
            result = process(batch)
        except oom_error:
            if not cuda or len(batch) <= 1:
                raise
            failed = True
        if failed:
            # Run recovery outside the except block to release traceback tensors.
            batch_size = max(1, len(batch) // 2)
            recover()
            print(f"CUDA memory limit reached; retrying with batch size {batch_size}.", flush=True)
            continue
        start += len(batch)
        yield start, result
