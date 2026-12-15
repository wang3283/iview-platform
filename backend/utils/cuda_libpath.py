"""Call before importing torch; fixes libcusparse missing nvJitLink symbols."""
from __future__ import annotations

import os
import sys


def apply_pytorch_cuda_libpath() -> bool:
    """Prepend the lib directories of the nvidia-* pip wheels to LD_LIBRARY_PATH.

    Returns:
        Whether at least one directory was added
    """
    if not sys.platform.startswith("linux"):
        return False

    try:
        import site
        import glob
    except ImportError:
        return False

    roots = set(site.getsitepackages())
    try:
        roots.update(site.getusersitepackages())
    except AttributeError:
        pass

    subdirs = (
        "nvjitlink/lib",
        "cusparse/lib",
        "cublas/lib",
        "cudnn/lib",
        "cuda_runtime/lib",
        "cufft/lib",
        "curand/lib",
        "cusolver/lib",
        "nccl/lib",
    )
    added: list[str] = []
    for root in roots:
        base = os.path.join(root, "nvidia")
        if not os.path.isdir(base):
            continue
        for sub in subdirs:
            lib_dir = os.path.join(base, sub.replace("/", os.sep))
            if os.path.isdir(lib_dir) and lib_dir not in added:
                added.append(lib_dir)

    if not added:
        return False

    current = os.environ.get("LD_LIBRARY_PATH", "")
    parts = [p for p in current.split(os.pathsep) if p]
    prefix = os.pathsep.join(added)
    if parts[: len(added)] != added:
        os.environ["LD_LIBRARY_PATH"] = prefix + ((os.pathsep + current) if current else "")
    return True


# Takes effect as soon as a Celery worker child process imports this module
apply_pytorch_cuda_libpath()
