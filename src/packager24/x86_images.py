"""SEA 2.4 x86 local image and recharge hooks. Runtime testing remains required."""
import hashlib
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile

from .private_png import image_header
from .x86_layout import expand, offset

HERE = Path(__file__).resolve().parent
CAVE = 0x4530000
LIMIT = 0x4550000
RAW_SHA256 = '6fc9891f936081ec9bfeecfc0b409fc96af7d350dcc08573fae591786cc75ca0'


def _payload(runtime):
    zig = os.environ.get('BH2018_ZIG_EXE') or os.environ.get('ZIG') or shutil.which('zig')
    if not zig:
        raise ValueError('Zig compiler is required for x86 image payload')
    with tempfile.TemporaryDirectory(prefix='bh24-images-') as tmp:
        dest = Path(tmp)
        (dest / 'images.inc').write_text(image_header(runtime), encoding='ascii')
        (dest / 'link.ld').write_text('SECTIONS { . = 0x4530000; .text : { *(.text.entry) *(.text*) *(.rodata*) *(.got*) } /DISCARD/ : { *(.comment) *(.note*) *(.eh_frame*) } }', encoding='ascii')
        env = dict(os.environ, ZIG_LOCAL_CACHE_DIR=str(dest / 'cache'))
        for source in ('x86_images.S', 'x86_images.c'):
            subprocess.run([zig, 'cc', '-target', 'x86-linux-musl', '-Os', '-ffreestanding', '-fPIC', '-fvisibility=hidden', '-fomit-frame-pointer', '-fno-builtin', '-fno-stack-protector', '-I', tmp, '-c', str(HERE/source), '-o', source+'.o'], cwd=tmp, env=env, check=True)
        subprocess.run([zig, 'ld.lld', '-T', 'link.ld', '--oformat=binary', '--no-undefined', '-o', 'payload', 'x86_images.S.o', 'x86_images.c.o'], cwd=tmp, env=env, check=True)
        return (dest/'payload').read_bytes()


def _jump(source, dest):
    return b'\xe9' + struct.pack('<i', dest-source-5)


def patch(raw: bytes, runtime: bytes) -> bytes:
    if hashlib.sha256(raw).hexdigest() != RAW_SHA256:
        raise ValueError('unexpected original SEA x86 ELF')
    expected = {0x181d63f: '5589e5535756', 0x1b1bab4: '5589e5535756',
                0x1572f65: '5589e5535756', 0x2877064: 'e8229b9dfe8b4424208b00',
                0x28771e3: '8d65f45e5f5b5dc3'}
    for va, value in expected.items():
        original = bytes.fromhex(value)
        if raw[offset(va):offset(va)+len(original)] != original:
            raise ValueError(f'x86 image/recharge preimage mismatch at {va:#x}')
    payload = _payload(runtime)
    if not 0x200 < len(payload) <= LIMIT-CAVE:
        raise ValueError('x86 image payload outside reserved segment')
    image = expand(raw)
    pos = offset(CAVE)
    if any(image[pos:pos+len(payload)]):
        raise ValueError('x86 image payload region occupied')
    image[pos:pos+len(payload)] = payload
    for site, target in ((0x181d63f,CAVE), (0x1b1bab4,CAVE+0x100)):
        image[offset(site):offset(site)+6] = _jump(site,target) + b'\x90'
    site=0x1572f65
    image[offset(site):offset(site)+6] = bytes.fromhex('31c0c3909090')
    site=0x2877064
    image[offset(site):offset(site)+5] = b'\xe8' + struct.pack('<i', CAVE+0x200-site-5)
    site=0x2877069
    image[offset(site):offset(site)+6] = _jump(site,0x28771e3) + b'\x90'
    return bytes(image)
