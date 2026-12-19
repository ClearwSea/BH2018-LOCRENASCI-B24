"""Build an optional art supplement from the original 2.4 assets and the JP 2.9 OBB."""
import argparse
import hashlib
import json
from zipfile import ZipFile, ZIP_DEFLATED
from pathlib import Path

ART = 'stigmata24/'
BUNDLES = ('stigmataicons_fc73fd296ca7024527ef75755e77f561.unity3d',
           'stigmatafigures/s4bn_95853dcc2b056def794317aa99218d85.unity3d')
ROOT = 'assets/Asb/android/spriteoutput/'


def remap(rows):
    """Swap only image references, preserving upgrade suffixes and gameplay data."""
    changed = set()
    for row in rows:
        identity = int(row['ID'])
        if identity in (31441, 31442, 31443):
            old, new = 'S4BN_3', 'S3AO_1'
        elif identity in (31451, 31452, 31453, 31454):
            old, new = 'S3AO_1', 'S4BN_3'
        else:
            continue
        for key in ('iconPath', 'imagePath', 'smallIcon', 'tattooPath'):
            a, b = old, new
            if key in ('smallIcon', 'tattooPath'):
                a, b = a.replace('_', '_tattoo_'), b.replace('_', '_tattoo_')
            if not row[key].endswith(a + ('_Upgrade' if key == 'imagePath' and identity in (31443,31454) else '')):
                raise ValueError(f'Unexpected {identity} {key}: {row[key]}')
            row[key] = row[key].replace(a, b)
        changed.add(identity)
    if len(changed) != 7:
        raise ValueError('Missing stigmata art rows')


def patch_bundle(raw, donor):
    import UnityPy
    base, source = UnityPy.load(raw), UnityPy.load(donor)
    if base.file.version_engine != source.file.version_engine or set(base.file.files) != set(source.file.files):
        raise ValueError('Incompatible stigmata bundles')
    def pair(env):
        return {o.type.name:o for o in env.objects if o.type.name in ('Sprite','Texture2D')
                and o.read().m_Name == 'S4BN_3'}
    target, replacements = pair(base), pair(source)
    expected = {o.path_id:o.get_raw_data() for o in base.objects}
    for kind in ('Texture2D', 'Sprite'):
        obj, replacement = target[kind], replacements[kind]
        if obj.path_id != replacement.path_id:
            raise ValueError('Sprite identity mismatch')
        expected[obj.path_id] = replacement.get_raw_data()
        obj.set_raw_data(expected[obj.path_id])
    result = base.file.save(packer='lz4')
    restored = UnityPy.load(result)
    if {o.path_id:o.get_raw_data() for o in restored.objects} != expected:
        raise ValueError('Unexpected bundle changes')
    if pair(restored)['Sprite'].read().image.tobytes() != replacements['Sprite'].read().image.tobytes():
        raise ValueError('Stigmata texture mismatch')
    return result


def unity_settings(raw, directory):
    """Unity 5.6 identifies its expansion by the final 65558 bytes of the ZIP."""
    old = b'b3302499795bbdb3ac585407e56fb071'
    if raw.count(old) != 1 or len(directory) < 65558:
        raise ValueError('Unexpected Unity expansion settings')
    new = hashlib.md5(directory[-65558:], usedforsecurity=False).hexdigest().encode('ascii')
    return raw.replace(old, new)


def stage_obb_art(sea, supplements, assets, manifest):
    """Ship two stored ZIP records and a relocated directory. Keep video imports unchanged."""
    from .validation import OBB, OBB_PACK
    import struct
    import zlib
    data = json.loads(manifest.read_bytes())
    entry, = [e for e in data['entries'] if e['path'] == OBB_PACK]
    replacements = {ROOT + n: supplements.read_bytes(ART+n) for n in BUNDLES}
    with ZipFile(sea) as outer, outer.open(OBB) as source, ZipFile(source) as z:
        source.seek(z.start_dir)
        directory = bytearray(source.read())
        offsets = {}
        pieces = []
        for name, raw in replacements.items():
            item = z.getinfo(name)
            source.seek(item.header_offset)
            header = bytearray(source.read(30))
            length, extra = struct.unpack_from('<HH', header, 26)
            header.extend(source.read(length + extra))
            if (item.compress_type != 0 or item.flag_bits & 8 or header[:4] != b'PK\x03\x04'
                    or header[30:30+length] != name.encode()):
                raise ValueError('Unsupported OBB record: '+name)
            fields = (zlib.crc32(raw),len(raw),len(raw))
            struct.pack_into('<III', header, 14, *fields)
            offsets[item.header_offset] = fields
            pieces.append((item.header_offset,len(header)+item.file_size,header+raw))
        pieces.sort()
        pos = 0
        for item in z.infolist():
            if directory[pos:pos+4] != b'PK\x01\x02' or struct.unpack_from('<I',directory,pos+42)[0] != item.header_offset:
                raise ValueError('Unsupported OBB central directory')
            if item.header_offset in offsets:
                struct.pack_into('<III', directory, pos+16, *offsets[item.header_offset])
            delta = sum(len(chunk)-size for start,size,chunk in pieces if start < item.header_offset)
            struct.pack_into('<I', directory, pos+42, item.header_offset+delta)
            pos += 46 + sum(struct.unpack_from('<HHH',directory,pos+28))
        if directory[pos:pos+4] != b'PK\x05\x06' or len(directory) != pos+22:
            raise ValueError('Unsupported OBB end record')
        delta = sum(len(chunk)-size for start,size,chunk in pieces)
        struct.pack_into('<I',directory,pos+16,z.start_dir+delta)
        pieces.append((z.start_dir,len(directory),directory))
        digest = hashlib.sha256()
        changes = []
        source.seek(0)
        for n,(start,size,chunk) in enumerate(pieces):
            while source.tell() < start:
                block = source.read(min(1024*1024,start-source.tell()))
                if not block:
                    raise ValueError('Truncated OBB')
                digest.update(block)
            source.seek(size,1)
            digest.update(chunk)
            (assets/f'stigmata-{n}.bin').write_bytes(chunk)
            changes.append(dict(offset=start,remove=size))
        if source.tell() != entry['size']:
            raise ValueError('Unexpected OBB length')
        entry['installed'] = dict(size=entry['size']+delta,sha256=digest.hexdigest(),changes=changes)
    manifest.write_text(json.dumps(data,indent=2)+'\n',encoding='utf-8')


def make(media, jp, original, output):
    with ZipFile(media) as outer, outer.open('obb/main.141.com.miHoYo.bh3oversea.obb') as stream, \
            ZipFile(stream) as sea, ZipFile(jp) as source:
        extra = {}
        for name in BUNDLES:
            key, = [n for n in source.namelist() if n.startswith(ROOT + name.rsplit('_',1)[0] + '_') and n.endswith('.unity3d')]
            extra[ART + name] = patch_bundle(sea.read(ROOT + name), source.read(key))
    with ZipFile(original) as src, ZipFile(output,'x') as dst:
        meta = json.loads(src.read('supplements.json'))
        for name in src.namelist():
            if name != 'supplements.json':
                dst.writestr(name, src.read(name))
        for name, raw in extra.items():
            dst.writestr(name, raw)
            meta['files'].append(dict(path=name, size=len(raw), sha256=hashlib.sha256(raw).hexdigest()))
        meta['file_count'] = len(meta['files'])
        meta['version'] += '+stigmata24'
        dst.writestr('supplements.json', json.dumps(meta, ensure_ascii=False, indent=2).encode(), ZIP_DEFLATED)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('media','jp','original','output'):
        parser.add_argument(name,type=Path)
    make(**vars(parser.parse_args()))
