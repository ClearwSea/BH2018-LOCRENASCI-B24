"""SEA 2.4 x86-only client layout. Keep all original section offsets stable."""
import hashlib
import struct

ORIGINAL_SHA256 = "6fc9891f936081ec9bfeecfc0b409fc96af7d350dcc08573fae591786cc75ca0"
FILE_SIZE = 71863440
FILE_BASE = (FILE_SIZE + 4095) & ~4095
CODE_BASE = 0x4520000
CODE_SIZE = 0x30000
BSS_END = 0x451d000
PH = struct.Struct("<8I")


def offset(va):
    if 0 <= va < 0x4488798:
        return va
    if CODE_BASE <= va < CODE_BASE + CODE_SIZE:
        return FILE_BASE + va - CODE_BASE
    raise ValueError(f"Unmapped x86 file address {va:#x}")


def expand(raw):
    if len(raw) != FILE_SIZE or hashlib.sha256(raw).hexdigest() != ORIGINAL_SHA256:
        raise ValueError("Expected original SEA 2.4 x86 library")
    if raw[:6] != b"\x7fELF\x01\x01" or struct.unpack_from("<H",raw,18)[0] != 3:
        raise ValueError("Expected little endian ELF32 EM_386")
    ph = struct.unpack_from("<I", raw, 28)[0]
    if struct.unpack_from("<HH", raw, 42) != (32,6):
        raise ValueError("Unexpected program headers")
    rw = PH.unpack_from(raw, ph+32)
    note = PH.unpack_from(raw, ph+96)
    if rw != (1,0x417a000,0x417a000,0x417a000,0x30e798,0x39d2ac,6,4096) or note != (4,244,244,244,36,36,4,4):
        raise ValueError("Unexpected SEA segment layout")
    out = bytearray(raw)
    out.extend(bytes(FILE_BASE + CODE_SIZE - FILE_SIZE))
    # Leave the build-id section intact. Reuse the note descriptor for a separate
    # read/execute segment. Mutable caches live exclusively in the zero-filled RW tail.
    struct.pack_into("<I", out, ph+32+20, BSS_END-rw[2])
    PH.pack_into(out, ph+96, 1,FILE_BASE,CODE_BASE,CODE_BASE,CODE_SIZE,CODE_SIZE,5,4096)
    return out
