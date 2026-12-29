#!/usr/bin/env python3
"""Offline image grouping. Run without arguments for the guided menu."""
from __future__ import annotations
import argparse
import csv
import hashlib
import html
import os
import shutil
import sys
import time
import traceback
import urllib.request
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps
from app_version import __version__
from scan_cache import DuplicateCache, default_cache_path, fingerprint
from scan_device import adaptive_batches, select_device
from safe_copy import copy_verified, move_verified
from image_quality import QUALITY_FIELDS, rank_duplicate_groups, rank_sort_key
try:
    from pillow_heif import register_heif_opener
    register_heif_opener()
except ImportError:
    pass

ROOT = Path(__file__).resolve().parent
EXTS = {'.jpg', '.jpeg', '.png', '.webp', '.bmp', '.tif', '.tiff', '.gif', '.avif', '.heic', '.heif'}
MODES = ('visual', 'person', 'duplicates')
PRESETS = {
    'strict': (0.88, 0.55, 4, 6),
    'balanced': (0.78, 0.47, 8, 10),
    'broad': (0.68, 0.40, 12, 16),
}
TREE_NAMES = {'visual': 'By_Visual_Similarity', 'person': 'By_Person', 'duplicates': 'Near_Duplicates'}
MODEL_ID = 'facebook/dinov2-small'
MODEL_ROOT = (
    Path(os.environ.get('LOCALAPPDATA', str(Path.home())))
    / 'ImageSorter' / 'models'
    if getattr(sys, 'frozen', False)
    else ROOT / 'models'
)

@dataclass
class Row:
    mode: str
    group: str
    source: Path
    score: str = ''
    note: str = ''
    destination: Path | None = None
    status: str = 'planned'
    quality: dict[str, str] = field(default_factory=dict)

def unit(v):
    v = np.asarray(v, dtype=np.float32).reshape(-1)
    n = np.linalg.norm(v)
    if not np.isfinite(n) or n < 1e-12:
        raise ValueError('Invalid feature vector')
    return v / n

def load_image(p: Path) -> Image.Image:
    with Image.open(p) as raw:
        return ImageOps.exif_transpose(raw).convert('RGB')

def discover(source: Path, output: Path, recursive: bool):
    source = source.resolve()
    output = output.resolve()
    paths = source.rglob('*') if recursive else source.glob('*')
    resolved = []
    for p in paths:
        try:
            if p.is_symlink() or not p.is_file() or p.suffix.lower() not in EXTS:
                continue
            p = p.resolve()
            if not p.is_relative_to(source) or p.is_relative_to(output):
                continue
            # Skip our earlier outputs if a user chooses an ancestor directory.
            if any(x.startswith('ImageSorter_Run_') for x in p.relative_to(source).parts[:-1]):
                continue
            resolved.append(p)
        except OSError:
            continue
    return sorted(set(resolved), key=lambda p: (str(p).casefold(), str(p)))

def grouped_embeddings(items, threshold):
    """Deterministic greedy clustering with a fixed anchor and mean center.
    Requiring BOTH reduces chaining; results still depend on input order."""
    if not items:
        return [], []
    dim = len(items[0][1])
    centers = np.zeros((len(items), dim), dtype=np.float32)
    anchors = np.zeros_like(centers)
    sums = np.zeros_like(centers)
    groups, scores = [], []
    for path, vector in items:
        x = unit(vector)
        n = len(groups)
        match = -1
        score = 1.0
        if n:
            c = centers[:n] @ x
            a = anchors[:n] @ x
            s = np.minimum(c, a)
            best = int(np.argmax(s))
            if float(s[best]) >= threshold:
                match, score = best, float(s[best])
        if match < 0:
            match = n
            anchors[match] = x
            centers[match] = x
            sums[match] = x
            groups.append([])
            scores.append([])
        else:
            sums[match] += x
            centers[match] = unit(sums[match])
        groups[match].append(path)
        scores[match].append(score)
    return groups, scores

def embedding_rows(mode, items, threshold, unavailable):
    groups, scores = grouped_embeddings(items, threshold)
    rows = []
    order = sorted(range(len(groups)), key=lambda i: (-len(groups[i]), i))
    n = 0
    for k in order:
        if len(groups[k]) >= 2:
            n += 1
            group = ('Person_' if mode == 'person' else 'Group_') + f'{n:04d}'
        else:
            group = '_Unmatched'
        for p, score in zip(groups[k], scores[k]):
            rows.append(Row(mode, group, p, f'{score:.3f}', 'Anchor' if p == groups[k][0] else ''))
    for p, reason in unavailable:
        rows.append(Row(mode, '_Review_' + reason, p, note=reason))
    return rows

def visual_features(paths, batch_size=12, device_preference='auto'):
    import torch
    from transformers import AutoImageProcessor, AutoModel
    device = select_device(device_preference, torch.cuda.is_available())
    print(f'Visual grouping: DINOv2 on {device.upper()}.', flush=True)
    # Only model files are downloaded; no user image is sent to any service.
    processor = AutoImageProcessor.from_pretrained(MODEL_ID, cache_dir=str(MODEL_ROOT / 'hf'), trust_remote_code=False, use_fast=False)
    model = AutoModel.from_pretrained(MODEL_ID, cache_dir=str(MODEL_ROOT / 'hf'), trust_remote_code=False, use_safetensors=True).eval().to(device)
    result, errors = [], []

    def process(batch):
        good, images, missing = [], [], []
        for p in batch:
            try:
                im = load_image(p)
                im.thumbnail((1280, 1280))
                good.append(p)
                images.append(im)
            except Exception as e:
                print(f'Skipped unreadable: {p.name}: {e}')
                missing.append((p, 'Unreadable'))
        found = []
        if images:
            boxed = [ImageOps.pad(im, (224, 224), color=(127, 127, 127)) for im in images]
            inp = processor(images=boxed, return_tensors='pt')
            inp = {k: v.to(device) for k,v in inp.items()}
            with torch.inference_mode():
                vecs = model(**inp).last_hidden_state[:, 0, :].float().cpu().numpy()
            found = [(p, unit(v)) for p, v in zip(good, vecs)]
        return found, missing

    for end, (found, missing) in adaptive_batches(
        paths, batch_size, process, torch.cuda.OutOfMemoryError,
        torch.cuda.empty_cache, cuda=device == 'cuda'
    ):
        result.extend(found)
        errors.extend(missing)
        print(f'Visual: {end}/{len(paths)}', flush=True)
    return result, errors

def download_model(name, subdir, min_bytes):
    MODEL_ROOT.mkdir(parents=True, exist_ok=True)
    dest = MODEL_ROOT / name
    if dest.exists() and dest.stat().st_size >= min_bytes:
        return dest
    url = f'https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/{subdir}/{name}'
    temp = dest.with_suffix('.download')
    print(f'Downloading {name} (first run only)...', flush=True)
    try:
        req = urllib.request.Request(url, headers={'User-Agent': 'LocalImageSorter/1.0'})
        with urllib.request.urlopen(req, timeout=90) as r, temp.open('wb') as f:
            shutil.copyfileobj(r, f)
        if temp.stat().st_size < min_bytes:
            raise RuntimeError('Model download was incomplete.')
        temp.replace(dest)
    finally:
        temp.unlink(missing_ok=True)
    return dest

def person_features(paths):
    import cv2
    yunet = download_model('face_detection_yunet_2023mar.onnx', 'face_detection_yunet', 100_000)
    sface = download_model('face_recognition_sface_2021dec.onnx', 'face_recognition_sface', 30_000_000)
    detect = cv2.FaceDetectorYN.create(str(yunet), '', (320, 320), 0.85, 0.3, 5000)
    recognise = cv2.FaceRecognizerSF.create(str(sface), '')
    result, errors = [], []
    for i, p in enumerate(paths, 1):
        try:
            im = load_image(p)
            im.thumbnail((1600, 1600))
            if min(im.size) < 32:
                errors.append((p, 'Too_Small'))
            else:
                bgr = cv2.cvtColor(np.array(im), cv2.COLOR_RGB2BGR)
                detect.setInputSize((bgr.shape[1], bgr.shape[0]))
                _, faces = detect.detect(bgr)
                if faces is None or not len(faces):
                    errors.append((p, 'No_Face'))
                elif len(faces) > 1:
                    errors.append((p, 'Multiple_Faces'))
                elif min(faces[0][2:4]) < 24:
                    errors.append((p, 'Small_Face'))
                else:
                    crop = recognise.alignCrop(bgr, faces[0])
                    vec = recognise.feature(crop).copy()
                    result.append((p, unit(vec)))
        except Exception as e:
            print(f'Face skipped: {p.name}: {e}')
            errors.append((p, 'Unreadable_or_Face_Error'))
        if i % 20 == 0 or i == len(paths):
            print(f'Person: {i}/{len(paths)}', flush=True)
    return result, errors

# A low-frequency 64-bit perceptual hash (grayscale DCT) plus 64-bit dHash.
# Combined comparison is less prone to false matches than either alone.
def _bits(flags):
    value = 0
    for b in flags:
        value = (value << 1) | int(bool(b))
    return value

_k = np.arange(8)[:,None]
_n = np.arange(32)[None,:]
_DCT = np.cos(np.pi * (2 * _n + 1) * _k / 64)
_DCT[0] /= np.sqrt(2)

def hashes(im):
    gray = im.convert('L')
    a = np.asarray(gray.resize((32,32), Image.Resampling.LANCZOS), dtype=np.float64)
    dct = _DCT @ a @ _DCT.T
    flat = dct.reshape(-1)
    ph = _bits(flat > np.median(flat[1:]))
    d = np.asarray(gray.resize((9,8), Image.Resampling.LANCZOS))
    dh = _bits((d[:,1:] > d[:,:-1]).ravel())
    return ph, dh, im.width / im.height, float(a.std())

class BKTree:
    def __init__(self):
        self.root = None
    def add(self, h, group_index):
        if self.root is None:
            self.root = [h, [group_index], {}]
            return
        node = self.root
        while True:
            dist = (h ^ node[0]).bit_count()
            if dist == 0:
                node[1].append(group_index)
                return
            if dist not in node[2]:
                node[2][dist] = [h, [group_index], {}]
                return
            node = node[2][dist]
    def query(self, h, radius):
        if self.root is None:
            return []
        hits, stack = [], [self.root]
        while stack:
            node = stack.pop()
            dist = (h ^ node[0]).bit_count()
            if dist <= radius:
                hits.extend((dist, idx) for idx in node[1])
            stack.extend(child for edge, child in node[2].items() if dist-radius <= edge <= dist+radius)
        return hits

def duplicate_fingerprint(p, cache=None):
    before = fingerprint(p)
    # Always re-read file bytes. Cache hits avoid decoding and perceptual hashing,
    # never the exact-content check (timestamps can be preserved by editors).
    with p.open('rb') as f:
        sha = hashlib.file_digest(f, 'sha256').hexdigest()
    values = cache.get(p, before, sha) if cache is not None else None
    if values is None:
        im = load_image(p)
        ph, dh, ratio, contrast = hashes(im)
        values = ph, dh, ratio, contrast, sha
        if fingerprint(p) != before:
            raise OSError('Image changed during duplicate scan')
        if cache is not None:
            cache.put(p, before, values)
    elif fingerprint(p) != before:
        raise OSError('Image changed during duplicate scan')
    return values


def duplicate_rows(paths, pmax, dmax, cache=None):
    tree, reps, groups, scores, errors = BKTree(), [], [], [], []
    exact = {}
    for i, p in enumerate(paths, 1):
        try:
            ph, dh, ratio, contrast, sha = duplicate_fingerprint(p, cache)
            match, score = None, None
            if sha in exact:
                match, score = exact[sha], 'exact bytes'
            elif contrast >= 5:
                # Avoid grouping unrelated almost-flat images merely by hash.
                possible = []
                for pd, j in tree.query(ph, pmax):
                    rh, rd, rr, rc = reps[j]
                    dd = (dh ^ rd).bit_count()
                    if rc >= 5 and dd <= dmax and abs(np.log(ratio / rr)) <= 0.12:
                        possible.append((pd+dd, pd, dd, j))
                if possible:
                    _, pd, dd, match = min(possible)
                    score = f'pHash {pd}/64; dHash {dd}/64'
            if match is None:
                match = len(groups)
                groups.append([])
                scores.append([])
                reps.append((ph, dh, ratio, contrast))
                tree.add(ph, match)
                score = 'anchor'
            exact[sha] = match
            groups[match].append(p)
            scores[match].append(score)
        except Exception as e:
            print(f'Duplicate check skipped: {p.name}: {e}')
            errors.append((p, 'Unreadable'))
        if i % 100 == 0 or i == len(paths):
            print(f'Duplicates: {i}/{len(paths)}', flush=True)
    rows, count = [], 0
    for k in sorted(range(len(groups)), key=lambda i: (-len(groups[i]), i)):
        if len(groups[k]) > 1:
            count += 1
            group = f'Duplicate_{count:04d}'
        else:
            group = '_Unmatched'
        for p, s in zip(groups[k], scores[k]):
            rows.append(Row('duplicates', group, p, s))
    rows.extend(Row('duplicates', '_Review_Unreadable', p, note=reason) for p, reason in errors)
    return rows

def collision_free(dest, used):
    candidate = dest
    count = 2
    while candidate.exists() or str(candidate).casefold() in used:
        candidate = dest.with_name(f'{dest.stem}__{count}{dest.suffix}')
        count += 1
    used.add(str(candidate).casefold())
    return candidate

def write_csv(run, rows):
    temp = run / 'manifest.csv.tmp'
    with temp.open('w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(['mode', 'group', 'source', 'destination', 'score', 'note', 'status', *QUALITY_FIELDS])
        for row in rows:
            w.writerow([row.mode, row.group, str(row.source), str(row.destination or ''), row.score, row.note, row.status, *[row.quality.get(k, '') for k in QUALITY_FIELDS]])
    temp.replace(run / 'manifest.csv')

def write_report(run, rows, action):
    by_group = defaultdict(list)
    for r in rows:
        by_group[(r.mode, r.group)].append(r)
    esc = html.escape
    parts = ['<!doctype html><html><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Image Sorter Review</title>',
    '<style>body{font:15px system-ui;background:#f5f6fa;color:#192132;margin:32px;max-width:1500px}h1{margin-bottom:3px}h2{margin-top:30px}section{background:white;border:1px solid #ddd;border-radius:10px;padding:14px;margin:12px 0}article{display:inline-block;width:160px;vertical-align:top;margin:5px}img{width:160px;height:125px;object-fit:contain;background:#e9eaf0;border-radius:5px}small{display:block;overflow-wrap:anywhere}a{color:#1556a1}summary{cursor:pointer;font-weight:600}</style>',
    f'<h1>Image Sorter Review</h1><p>Action: {esc(action)}. Full file list and scores: <a href="manifest.csv">manifest.csv</a>. Only the first 12 images in each group are displayed.</p>',
    '<p>Groups are suggestions, not guaranteed matches. Review before moving files. Unmatched images are not copied or moved. Any quality ranks are scan-time, group-relative heuristics, not deletion decisions.</p>']
    for mode in MODES:
        entries = [(g, rr) for (m,g),rr in by_group.items() if m == mode]
        if not entries:
            continue
        matched = sum(len(rr) for g,rr in entries if not g.startswith('_'))
        parts.append(f'<h2>{esc(TREE_NAMES[mode].replace("_"," "))} — {matched} grouped images</h2>')
        for g, rr in entries:
            if mode == 'duplicates' and any(r.quality.get('quality_rank') for r in rr):
                rr = sorted(rr, key=lambda r: rank_sort_key(r.quality))
            label = f'{g} ({len(rr)} images)'
            parts.append(f'<section><details {"open" if not g.startswith("_") else ""}><summary>{esc(label)}</summary>')
            for r in rr[:12]:
                if r.status in ('copied', 'moved') and r.destination and r.destination.exists():
                    path = r.destination
                elif r.status.startswith('source moved to '):
                    path = Path(r.status[len('source moved to '):])
                else:
                    path = r.source
                uri = esc(path.as_uri(), quote=True)
                quality = r.quality
                quality_html = ''
                if quality.get('quality_width'):
                    dimensions = f"{quality['quality_width']} × {quality['quality_height']}"
                    quality_html += f'<small>{esc(dimensions)} · {esc(quality.get("quality_format", ""))}</small>'
                if quality.get('quality_rank'):
                    label = f"Rank {quality['quality_rank']} · {quality['quality_score']}/100"
                    quality_html += f'<small><strong>{esc(label)}</strong></small>'
                if quality.get('quality_note'):
                    quality_html += f'<small>{esc(quality["quality_note"])}</small>'
                parts.append(f'<article><a href="{uri}"><img loading="lazy" src="{uri}" alt="{esc(path.name, quote=True)}"></a><small>{esc(path.name)}</small><small>{esc(r.score or r.note)}</small>{quality_html}<small>{esc(r.status)}</small></article>')
            if len(rr) > 12:
                parts.append(f'<p>{len(rr)-12} more; see manifest.csv.</p>')
            parts.append('</details></section>')
    parts.append('</html>')
    (run / 'review.html').write_text('\n'.join(parts), encoding='utf-8')

def sort_images(source, output, mode, action, preset, recursive, yes=False, visual_threshold=None, face_threshold=None, batch_size=12, cache_duplicates=False, device_preference='auto', rank_quality=False):
    source, output = source.expanduser().resolve(), output.expanduser().resolve()
    if not source.is_dir():
        raise ValueError('Source folder does not exist.')
    if source == output:
        raise ValueError('Choose an output folder different from the source folder.')
    if source.is_relative_to(output):
        raise ValueError('The output folder cannot be an ancestor of the input folder.')
    if mode == 'all' and action == 'move':
        raise ValueError('All mode supports preview/copy only: the same image can belong to several trees.')
    paths = discover(source, output, recursive)
    if not paths:
        print('No supported images found.')
        return None
    print(f'Found {len(paths)} images in {source}')
    vt, ft, pm, dm = PRESETS[preset]
    vt = visual_threshold if visual_threshold is not None else vt
    ft = face_threshold if face_threshold is not None else ft
    if not 0.0 < vt <= 1.0 or not 0.0 < ft <= 1.0:
        raise ValueError('Thresholds must be greater than 0 and no more than 1.')
    modes = MODES if mode == 'all' else (mode,)
    rows = []
    # Complete analysis before any file is copied/moved.
    for m in modes:
        print(f'\n--- {TREE_NAMES[m]} ---')
        if m == 'visual':
            items, missing = visual_features(paths, batch_size, device_preference)
            rows.extend(embedding_rows(m, items, vt, missing))
        elif m == 'person':
            items, missing = person_features(paths)
            rows.extend(embedding_rows(m, items, ft, missing))
        else:
            if cache_duplicates:
                with DuplicateCache(default_cache_path()) as cache:
                    rows.extend(duplicate_rows(paths, pm, dm, cache))
                    print(f'Duplicate cache: {cache.hits} hits, {cache.misses} misses.', flush=True)
            else:
                rows.extend(duplicate_rows(paths, pm, dm))
    if rank_quality and 'duplicates' in modes:
        print('\n--- Duplicate quality review ---', flush=True)
        rank_duplicate_groups(rows, lambda done, total: print(f'Quality: {done}/{total}', flush=True)
                              if done % 20 == 0 or done == total else None)
    output.mkdir(parents=True, exist_ok=True)
    run = output / time.strftime('ImageSorter_Run_%Y%m%d_%H%M%S')
    while run.exists():
        run = run.with_name(run.name + '_2')
    run.mkdir()
    used = set()
    for r in rows:
        if r.group.startswith('_'):
            r.status = 'left_in_source'
            continue
        dest = run / TREE_NAMES[r.mode] / r.group / r.source.name
        r.destination = collision_free(dest, used)
    write_csv(run, rows)
    write_report(run, rows, 'preview')
    print('\nGrouping results:')
    for m in modes:
        matched = [r for r in rows if r.mode == m and not r.group.startswith('_')]
        groups = len({r.group for r in matched})
        print(f'  {m}: {groups} groups, {len(matched)} grouped images, {sum(r.mode == m for r in rows)-len(matched)} unmatched/review')
    print(f'Review: {run / "review.html"}')
    if action == 'move' and not yes:
        print('Moving changes the original folder. Review the HTML report first.')
        if input('Type MOVE to proceed (anything else cancels): ').strip() != 'MOVE':
            print('Cancelled. The preview is saved.')
            return run
    if action == 'copy' and not yes:
        size = sum(r.source.stat().st_size for r in rows if r.destination)
        if input(f'Copy {size / 1024**3:.2f} GiB of grouped images? [y/N]: ').strip().lower() != 'y':
            print('Cancelled. The preview is saved.')
            return run
    if action != 'preview':
        try:
            for idx, r in enumerate(rows, 1):
                if r.destination is None:
                    continue
                try:
                    # The CLI and GUI use the same SHA-256 verified transfer.
                    (move_verified if action == 'move' else copy_verified)(r.source, r.destination)
                    r.status = 'copied' if action == 'copy' else 'moved'
                except Exception as e:
                    r.status = 'error: ' + str(e)
                    print(f'File operation failed: {r.source}: {e}')
                finally:
                    # Append a compact progress journal after each move.
                    if action == 'move':
                        with (run / 'move_journal.csv').open('a', encoding='utf-8', newline='') as journal:
                            csv.writer(journal).writerow([str(r.source), str(r.destination), r.status])
                            journal.flush()
                            os.fsync(journal.fileno())
                        if idx % 100 == 0:
                            write_csv(run, rows)
        finally:
            write_csv(run, rows)
            write_report(run, rows, action)
    print(f'\nDone. Output: {run}')
    return run

def prompt_choice(label, options, default):
    print(label)
    for i, value in enumerate(options, 1):
        print(f'  {i}. {value}')
    value = input(f'Choose [{default}]: ').strip() or str(default)
    if not value.isdigit() or not 1 <= int(value) <= len(options):
        raise ValueError('Invalid selection.')
    return options[int(value)-1]

def clean_path(s):
    return Path(s.strip().strip('"').strip("'"))

def interactive():
    print('IMAGE SORTER | Local automatic image grouping')
    raw_source = input('Input images folder (paste path): ').strip()
    if not raw_source:
        raise ValueError('Input folder is required.')
    source = clean_path(raw_source)
    default = source.resolve().parent / (source.resolve().name + '_Sorted')
    answer = input(f'Output folder [{default}]: ').strip()
    output = clean_path(answer) if answer else default
    mode = prompt_choice('Grouping mode:', ['all', 'visual', 'person', 'duplicates'], 1)
    action = prompt_choice('Action:', ['preview', 'copy'] if mode == 'all' else ['preview', 'copy', 'move'], 1)
    preset = prompt_choice('Matching sensitivity:', ['strict', 'balanced', 'broad'], 2)
    recursive = input('Scan subfolders? [Y/n]: ').strip().lower() != 'n'
    path = sort_images(source, output, mode, action, preset, recursive)
    if path and os.name == 'nt':
        if input('Open the visual review? [Y/n]: ').strip().lower() != 'n':
            os.startfile(str(path / 'review.html'))

def main():
    if len(sys.argv) == 1:
        interactive()
        return
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--version', action='version', version=f'ImageSorter {__version__}')
    p.add_argument('source', type=Path)
    p.add_argument('--output', type=Path)
    p.add_argument('--mode', choices=['all', *MODES], default='all')
    p.add_argument('--action', choices=['preview','copy','move'], default='preview')
    p.add_argument('--preset', choices=list(PRESETS), default='balanced')
    p.add_argument('--flat', action='store_true', help='Do not scan subfolders')
    p.add_argument('--yes', action='store_true', help='Skip copy/move confirmation')
    p.add_argument('--visual-threshold', type=float)
    p.add_argument('--face-threshold', type=float)
    p.add_argument('--batch-size', type=int, default=12)
    p.add_argument('--device', choices=['auto', 'cpu', 'cuda'], default='auto',
                   help='Visual model device; CUDA requires a compatible PyTorch build')
    p.add_argument('--cache', action='store_true',
                   help='Opt in to local duplicate fingerprint caching')
    p.add_argument('--quality', action='store_true',
                   help='Rank matched duplicate images for review; does not change transfer selection')
    args = p.parse_args()
    if args.batch_size < 1:
        p.error('--batch-size must be positive')
    src = args.source.resolve()
    out = args.output or src.parent / (src.name + '_Sorted')
    sort_images(src, out, args.mode, args.action, args.preset, not args.flat, args.yes, args.visual_threshold, args.face_threshold, args.batch_size, args.cache, args.device, args.quality)

if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        print('\nStopped by user. Completed file operations may remain; check the output and journals.')
        sys.exit(130)
    except Exception as exc:
        print(f'\nERROR: {exc}', file=sys.stderr)
        traceback.print_exc()
        sys.exit(1)
