"""SEA 2.4 x86 startup and local UI patches; runtime validation is still required."""
import struct

from .x86_layout import expand, offset


def _rel(op, site, target):
    return bytes([op]) + struct.pack('<i', target - site - 5)


def patch(raw: bytes) -> bytes:
    image = expand(raw)

    def change(va, old, new):
        old = bytes.fromhex(old) if isinstance(old, str) else old
        pos = offset(va)
        if image[pos:pos + len(old)] != old or len(new) != len(old):
            raise ValueError(f'x86 startup preimage mismatch at {va:#x}')
        image[pos:pos + len(old)] = new

    def cave(va, code):
        change(va, bytes(len(code)), code)

    # GetGlobalDispatchUrl is called twice by the original dispatch iterator.
    # The first return address selects the region URL, as in the ARM patch.
    base = 0x4520000
    global_url = 0x4520100
    region_url = 0x4520180
    pic = base + 5
    code = bytearray.fromhex('e800000000 58 8b0c24 29c1 81f9')
    code += struct.pack('<i', 0x159f530 - pic)
    code += bytes.fromhex('8d88') + struct.pack('<i', global_url - pic)
    code += bytes.fromhex('7506 8d88') + struct.pack('<i', region_url - pic)
    code += bytes.fromhex('894c2408 c744240400000000 c744240c00000000')
    code += _rel(0xe9, base + len(code), 0x27a9a88)
    cave(base, code)
    cave(global_url, 'http://127.0.0.1:9180/dispatch/global'.encode('utf-16le') + b'\0\0')
    cave(region_url, 'http://127.0.0.1:9180/dispatch/region'.encode('utf-16le') + b'\0\0')
    change(0x2b80aa9, '5589e55357', _rel(0xe9, 0x2b80aa9, base))

    # Absent overrides become false; present overrides still supply bytes 26/27.
    for site, target, pre, test, load in (
        (0x1258c3c, 0x4520200, '8078240074378a4826', '80782400b100', '8a4826'),
        (0x1258c7c, 0x4520240, '80782500742f8a5027', '80782500b200', '8a5027'),
    ):
        stub = bytearray.fromhex(test + '7403' + load)
        stub += _rel(0xe9, target + len(stub), site + 9)
        cave(target, stub)
        change(site, pre, _rel(0xe9, site, target) + b'\x90' * 4)

    # Take NormalLogin directly, keeping its original initialization.
    change(0x1bbbbbb, '7437', bytes.fromhex('eb37'))

    # Google and Facebook delegate to MiHoYoLoginUI; that entry calls LoginTest.
    for site, original, target in (
        (0x1a63bbc, 'e89f622d01', 0x2d39f15),
        (0x1a63c7e, 'e8d5622d01', 0x2d39f15),
        (0x2d39f43, 'e80a70bfff', 0x292d282),
    ):
        change(site, original, _rel(0xe8, site, target))
    for site, before in ((0x292d483, 'e890cf3dfe'), (0x292d4a8, 'e86bcf3dfe')):
        change(site, before, b'\x90' * 5)

    # Match the ARM feedback, gacha comment and card deletion callback patches.
    for site, before in ((0x1a9fc20, '55'), (0x14bbeb5, '55'), (0x179d340, '55')):
        change(site, before, b'\xc3')

    # Select the existing local security UI branch.
    change(0x178e5de, '8b44242c890424', _rel(0xe9, 0x178e5de, 0x178e61f) + b'\x90\x90')
    return bytes(image)
