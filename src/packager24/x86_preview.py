"""Combine the three SEA x86 patch sets against a single validated base."""
from hashlib import sha256

from . import x86_battle, x86_images, x86_startup
from .x86_layout import expand, FILE_BASE


def patch(raw: bytes, runtime: bytes):
    base = expand(raw)
    combined = bytearray(base)
    report = {}
    for module, args, lo, hi in (
        (x86_startup, (raw,), 0, 0x4000),
        (x86_battle, (raw,), 0x4000, 0x10000),
        (x86_images, (raw, runtime), 0x10000, 0x30000),
    ):
        result = module.patch(*args)
        name = module.__name__.split('.')[-1]
        if len(result) != len(base):
            raise ValueError(f"{name} changed ELF size")
        edits = []
        for page in range(0, len(base), 4096):
            if base[page:page+4096] == result[page:page+4096]:
                continue
            for i in range(page, min(page+4096, len(base))):
                if base[i] == result[i]:
                    continue
                if combined[i] != base[i] or not (
                    4096 <= i < 0x417a000 or FILE_BASE+lo <= i < FILE_BASE+hi
                ):
                    raise ValueError(f"{name} conflicting or invalid edit at {i:#x}")
                combined[i] = result[i]
                edits.append(i)
        if not edits or edits[0] >= FILE_BASE or edits[-1] < FILE_BASE:
            raise ValueError(f"incomplete {name}")
        report[name] = dict(sha256=sha256(result).hexdigest(), changed_bytes=len(edits))
    report["merged"] = sha256(combined).hexdigest()
    return bytes(combined), report
