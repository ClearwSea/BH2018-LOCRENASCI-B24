"""B24 x86 map, bridge, abyss timer, damage and training hooks.

Offsets are derived from the unmodified SEA 2.4 i386 ELF.  All branch targets
are relative, so the code is position-independent under the Android loader.
"""
import struct


def _rel(op, site, target):
    return op + struct.pack('<i', target - site - len(op) - 4)


def _write(image, site, expected, replacement):
    if image[site:site + len(expected)] != expected:
        raise ValueError(f'x86 battle preimage mismatch at {site:#x}')
    if len(replacement) > len(expected):
        raise ValueError(f'x86 battle patch overflows site {site:#x}')
    image[site:site + len(expected)] = replacement + b'\x90' * (len(expected) - len(replacement))


def _split():
    # static getter's first argument carries the avatar ID for InteractBegin;
    # generic UI callers pass zero. Follow the existing ARM avatar split.
    code = bytearray.fromhex('8b44240485c0')
    branches = []
    def true_if_equal():
        code.extend(b'\x74\x00'); branches.append(len(code)-1)
    true_if_equal()
    for value in (111, 112, 511):
        code.extend(b'\x3d' + struct.pack('<I', value)); true_if_equal()
    code.extend(bytes.fromhex('3d580200000f9dc00fb6c0c3'))
    yes = len(code)
    code.extend(bytes.fromhex('b801000000c3'))
    for p in branches:
        code[p] = yes - (p + 1)
    return bytes(code)


# Reproducible source: x86_battle_training.S and x86_battle_training.ld.
_TRAINING = bytes.fromhex(
    'e8cc1d50fd9c6083ec0cc7042400000000e8c1f7a5fea90f0000000f858e000000b827010000bb9cffffffe800000000'
    '5981c18900000031d231f6cd8085c0786e89c789c389e1ba07000000b803000000cd8089c589fbb806000000cd80b82d'
    '010000bb9cffffffe8000000005981c14c00000031d2cd8085c0753383fd06752e813c2431303939752566817c240438'
    '0a751cc7042400000000c7442404f62a0000c744240800000000e8e473a4fd83c40c619de9c568adfd2f646174612f64'
    '6174612f636f6d2e6d69486f596f2e6268336f7665727365612f66696c65732f676d2d6d61696c626f782f626174746c'
    '652d6f70656e00'
)

# Reproducible source: x86_battle_damage.S and x86_battle_damage.ld.
_DAMAGE = bytes.fromhex(
    '9c6083ec2066837e6a030f854e010000e8000000005d81c5eb6cffff8b7d0085ff7559b827010000bb9cffffffe80000'
    '00005981c14401000031d231f6cd80bf1400000085c0782989c389e1ba05000000b803000000cd8089c2b806000000cd'
    '8083fa04750b833c24017505bf0100000031c0f00fb17d00740289c783ff140f85d90000008b742424f30f7f04240fae'
    '5c2410c7442414801f00000fae542414e8000000005d81c5cd0000008b460885c074233d0000807f731c660f6ec0f30f'
    '594500660f7ec03d0000807f7205b8ffff7f7f8946088b460c85c074233d0000807f731c660f6ec0f30f594500660f7e'
    'c03d0000807f7205b8ffff7f7f89460c8b461485c074233d0000807f731c660f6ec0f30f594500660f7ec03d0000807f'
    '7205b8ffff7f7f8946148b461085c074233d0000807f731c660f6ec0f30f594500660f7ec03d0000807f7205b8ffff7f'
    '7f8946100fae542410f30f6f042483c420619dc786dc00000002000000e94a6adbfd0000a0412f646174612f64617461'
    '2f636f6d2e6d69486f596f2e6268336f7665727365612f66696c65732f64616d6167652d6d6f64652e62696e00'
)

def patch(raw):
    from .x86_layout import expand, offset
    image = expand(raw)
    prologue = bytes.fromhex('5589e55383e4f083ec20e8000000005b')
    for site in (0x22c8008, 0x22c80ea):
        _write(image, site, prologue, bytes.fromhex('31c0c3'))
    _write(image, 0x22cde13, prologue, bytes.fromhex('b801000000c3'))
    _write(image, 0x22c8079, bytes.fromhex(
        '5589e55383e4f083ec20e8000000005b81c3203f0d028a83fde3130084c07517'
        '8d83f8c128ff8b00890424e825f01dfec683fde31300018d83705c12008b0089'), _split())
    _write(image, 0x1a4d86c, bytes.fromhex('c7042400000000'), bytes.fromhex('893c24'))
    # Count <= 0 already takes this same clean return; force that branch.
    _write(image, 0x1a4f41a, bytes.fromhex('0f8e45010000'),
           _rel(b'\xe9', 0x1a4f41a, 0x1a4f565))
    # Bypass the BodyPartSwitches rejection only.
    _write(image, 0x19faa77, bytes.fromhex('0f84b7010000'), b'')
    if image[0x1a9cdaa:0x1a9cdba] != bytes.fromhex('8d837c8d0f008b00f680b20000000174'):
        raise ValueError('x86 classic map destination preimage mismatch')
    _write(image, 0x1a9d22b, bytes.fromhex('89742404890424'),
           _rel(b'\xe9', 0x1a9d22b, 0x1a9cdaa))
    # Existing native null response throws; preserve that path, but treat a
    # response whose data pointer is absent as no countdown (same as ARM).
    cave = 0x4524000
    code = bytearray(bytes.fromhex('85c0'))
    code += _rel(b'\x0f\x84', cave + len(code), 0x1e3467a)
    code += bytes.fromhex('83782800')
    code += _rel(b'\x0f\x84', cave + len(code), 0x1e3466d)
    code += _rel(b'\xe9', cave + len(code), 0x1e345ba)
    c = offset(cave)
    if any(image[c:c + len(code)]) or len(image[c:c + len(code)]) != len(code):
        raise ValueError('x86 battle timer cave unavailable')
    image[c:c + len(code)] = code
    _write(image, 0x1e345b2, bytes.fromhex('85c00f84c0000000'),
           _rel(b'\xe9', 0x1e345b2, cave))
    # Replace the existing call with a jump: the helper calls the same base
    # update with the original argument stack, then polls the one-shot mailbox.
    training_va = 0x4524100
    training_offset = offset(training_va)
    if (len(image[training_offset:training_offset + len(_TRAINING)]) != len(_TRAINING)
            or any(image[training_offset:training_offset + len(_TRAINING)])):
        raise ValueError('x86 training cave unavailable')
    image[training_offset:training_offset + len(_TRAINING)] = _TRAINING
    _write(image, 0x1ffaa79, bytes.fromhex('e853b4a2ff'),
           _rel(b'\xe9', 0x1ffaa79, training_va))
    damage_va = 0x4524300
    damage_offset = offset(damage_va)
    if (len(image[damage_offset:damage_offset + len(_DAMAGE)]) != len(_DAMAGE)
            or any(image[damage_offset:damage_offset + len(_DAMAGE)])):
        raise ValueError('x86 damage cave unavailable')
    image[damage_offset:damage_offset + len(_DAMAGE)] = _DAMAGE
    _write(image, 0x22daeb2, bytes.fromhex('c786dc00000002000000'),
           _rel(b'\xe9', 0x22daeb2, damage_va))
    return bytes(image)
