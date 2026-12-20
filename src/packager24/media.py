"""Build and verify the mandatory external video pack (client-videos-24.zip).

Uses 7.x PC StreamingAssets/Video (*.usm) for the current CGs + BH2018-Supplements.zip
(videos/*.mp4) for the 16 older CGs absent from 7.x PC, transcoded with Base ffmpeg.
"""
import json
import subprocess
from functools import lru_cache
from mmap import mmap, ACCESS_READ
from pathlib import Path
from zipfile import ZipFile, ZIP_STORED

import hashlib
from .validation import OBB, OBB_PACK, VIDEO, hash_file, verify_video

SRC_ROOT = Path(__file__).resolve().parents[1]


def inventory():
    data = json.loads((SRC_ROOT / "rules/video-inventory.json").read_text(encoding="utf-8"))
    return data["videos"], set(data["required_audio"])


@lru_cache(maxsize=4)
def _can_decode_mp4(executable):
    # The portable Builder includes an intentionally USM-only FFmpeg.
    def supports(option, name):
        output = subprocess.check_output([str(executable), '-hide_banner', option])
        return any(name in row.split()[1].split(b',') for row in output.splitlines()
                   if len(row.split()) >= 2)
    return supports('-demuxers', b'mov') and supports('-muxers', b'null')


def _mp4_tracks(data):
    """Read non-fragmented MP4 tracks and validate chunk/sample boundaries."""
    def uint(pos, n=4):
        return int.from_bytes(data[pos:pos+n], 'big')

    def require(test):
        if not test:
            raise ValueError('MP4 容器或采样表损坏')

    def boxes(pos, end):
        while pos < end:
            require(end-pos >= 8)
            size = uint(pos)
            name = data[pos+4:pos+8]
            header = 8
            if size == 1:
                header = 16
                size = uint(pos+8, 8)
            elif not size:
                size = end-pos
            require(header <= size <= end-pos)
            yield name, (pos+header, pos+size)
            pos += size

    def child(parent, name, minimum=0):
        rows = [span for key, span in boxes(*parent) if key == name]
        require(len(rows) == 1 and rows[0][1]-rows[0][0] >= minimum)
        return rows[0]

    root = (0, len(data))
    child(root, b'ftyp', 8)
    moov = child(root, b'moov')
    media = [span for key, span in boxes(*root) if key == b'mdat']
    require(media)
    tracks = set()
    for key, track in boxes(*moov):
        if key != b'trak':
            continue
        mdia = child(track, b'mdia')
        h, _ = child(mdia, b'hdlr', 12)
        kind = data[h+8:h+12]
        if kind not in (b'vide', b'soun'):
            continue
        table = child(child(mdia, b'minf'), b'stbl')
        desc, end = child(table, b'stsd', 16)
        entries = list(boxes(desc+8, end))
        require(entries and len(entries) == uint(desc+4))
        sz, end = child(table, b'stsz', 12)
        unit, count = uint(sz+4), uint(sz+8)
        require(count and end-sz == 12+(0 if unit else 4*count))
        offsets = [(k,span) for k,span in boxes(*table) if k in (b'stco', b'co64')]
        require(len(offsets) == 1)
        typ, (co, end) = offsets[0]
        width = 4 if typ == b'stco' else 8
        chunks = uint(co+4)
        require(chunks and end-co == 8+width*chunks)
        sc, end = child(table, b'stsc', 20)
        require(end-sc == 8+12*uint(sc+4))
        rules = [(uint(p),uint(p+4),uint(p+8)) for p in range(sc+8,end,12)]
        require(rules[0][0] == 1 and rules[-1][0] <= chunks)
        step = sample = 0
        for i in range(chunks):
            if step+1 < len(rules) and rules[step+1][0] == i+1:
                step += 1
            _, n, index = rules[step]
            require(n and sample+n <= count and 1 <= index <= len(entries))
            offset = uint(co+8+i*width, width)
            length = unit*n if unit else sum(uint(sz+12+j*4) for j in range(sample,sample+n))
            require(length and any(lo <= offset and offset+length <= hi for lo,hi in media))
            sample += n
        require(sample == count and step+1 == len(rules))
        tracks.add(kind)
    return tracks


def _verify_mp4_with_ffmpeg(ffmpeg_exe: Path, mp4_path: Path, *, require_audio: bool = False) -> bool:
    size = mp4_path.stat().st_size
    if size < 1024:
        raise ValueError(f"视频文件过小或为空：{mp4_path.name} ({size} bytes)")
    with mp4_path.open('rb') as source, mmap(source.fileno(), 0, access=ACCESS_READ) as data:
        tracks = _mp4_tracks(data)
    if b'vide' not in tracks or require_audio and b'soun' not in tracks:
        raise ValueError(f"缺少必要视频或音频轨道：{mp4_path.name}")
    if not _can_decode_mp4(ffmpeg_exe):
        return b'soun' in tracks
    # Decode both tracks, including the last packets. A container header alone
    # cannot tell whether a track has usable frames.
    args = [str(ffmpeg_exe), '-nostdin', '-hide_banner', '-v', 'error', '-xerror',
            '-i', str(mp4_path), '-map', '0:v:0', '-map', '0:a:0' if require_audio else '0:a:0?',
            '-abort_on', 'empty_output_stream', '-f', 'null', '-']
    checked = subprocess.run(args, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    if checked.returncode:
        raise ValueError(f"视频解码失败 {mp4_path.name}: {checked.stderr.decode('utf8', 'replace')[-400:]}")
    return b'soun' in tracks


def build_media(out: Path, resources7x: Path, supplements_bundle, ffmpeg_exe: Path, sea_xapk: Path = None, progress=None):
    names, required_audio = inventory()
    video_dir = Path(resources7x) / "Video"
    if not video_dir.is_dir():
        raise FileNotFoundError(f"7.x PC 资源目录缺少 Video 文件夹：{video_dir}")
    staging = out / "_intermediate" / "media"
    staging.mkdir(parents=True, exist_ok=True)
    refs = []
    total = len(names)
    for idx, name in enumerate(names, 1):
        target = staging / (name + ".mp4")
        supp_rel = f"videos/{name}.mp4"
        mode = None
        src_desc = None
        if supplements_bundle.exists(supp_rel):
            target.write_bytes(supplements_bundle.read_bytes(supp_rel))
            mode = "supplements"
            src_desc = supp_rel
        else:
            candidates = [video_dir / (name + ".usm")]
            if not candidates[0].is_file():
                candidates = [video_dir / f"{name}_{i}.usm" for i in (1, 2, 3)]
                if name[-2:] in ("_1", "_2", "_3"):
                    candidates.append(video_dir / (name[:-2] + ".usm"))
            candidates = [p for p in candidates if p.is_file()]
            if len(candidates) > 1:
                raise ValueError(f"7.x Video 目录存在多个同名候选：{name}")
            if not candidates:
                raise FileNotFoundError(f"缺少视频源（7.x PC 与补充包均未找到）：{name}")
            source = candidates[0]
            cmd = [
                str(ffmpeg_exe), "-nostdin", "-v", "error", "-xerror", "-y",
                "-i", str(source),
                "-map", "0:v:0", "-map", "0:a:0?",
                "-c:v", "copy",
                "-c:a", "aac", "-b:a", "192k",
                "-sn", "-dn", "-movflags", "+faststart",
                str(target),
            ]
            subprocess.run(cmd, check=True)
            mode = "usm"
            src_desc = str(source)
        need_audio = name in required_audio
        has_audio = _verify_mp4_with_ffmpeg(ffmpeg_exe, target, require_audio=need_audio)
        refs.append({"name": name, "mode": mode, "source": src_desc, "bytes": target.stat().st_size, "sha256": hash_file(target), "audio_required": need_audio, "has_audio_track": has_audio})
        if progress and (idx == 1 or idx % 10 == 0 or idx == total):
            progress(f"视频资源处理中 ({idx}/{total})：{name}")
    (staging / "Version.txt").write_text(
        "".join("Video/" + n + ".mp4\t1\n" for n in names),
        encoding="utf-8",
        newline="\n",
    )
    entries = []
    video_zip = out / "client-videos-24.zip"
    with ZipFile(video_zip, "w", ZIP_STORED, allowZip64=True) as z:
        for p in sorted(staging.iterdir()):
            member = VIDEO + p.name
            z.write(p, member)
            entries.append({"path": member, "size": p.stat().st_size, "sha256": hash_file(p), "pack": "video"})
        if sea_xapk is not None:
            if progress:
                progress("正在写入主游戏数据包（OBB，约 1.3 GB）……")
            with ZipFile(sea_xapk) as outer, outer.open(OBB) as src, z.open(OBB_PACK, "w") as dst:
                h = hashlib.sha256()
                obb_size = 0
                while True:
                    chunk = src.read(4 * 1024 * 1024)
                    if not chunk:
                        break
                    dst.write(chunk)
                    h.update(chunk)
                    obb_size += len(chunk)
            entries.append({"path": OBB_PACK, "size": obb_size, "sha256": h.hexdigest(), "pack": "video"})
    manifest = out / "client-resources.json"
    manifest.write_text(json.dumps({"version": "bh2018-open-1", "entries": entries}, indent=2) + "\n", encoding="utf-8")
    verify_video(video_zip, manifest)
    return refs
