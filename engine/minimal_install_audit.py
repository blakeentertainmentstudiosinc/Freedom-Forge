"""WWE 2K26 minimum-install *candidate* audit (strictly read-only).

It compares the game's actual CAK file/folder catalog with the maintained
hash->path dictionary. It does not claim runtime dependencies are proven,
and never moves, deletes, edits, or repacks files.
"""
from __future__ import annotations

import argparse
import collections
import csv
import json
import re
import os
from pathlib import Path

MODE_PREFIXES = {
    'myfaction': (
        'MyFMode/', 'StateMachine/MyFaction/', 'UI/Assets/2K22_myfaction/',
        'UI/Projects/MyFaction/', 'Features/MyFaction/',
    ),
    'island': (
        'Orion/', 'Features/Orion/', 'Movies/Orion/',
        'UI/Projects/Orion/',
    ),
    'showcase': (
        'Features/Showcase/', 'Movies/Showcase/',
        'StateMachine/Showcase/', 'UI/Projects/Showcase/',
    ),
}

# Preserve animations even if a future mode-specific subtree overlaps.
ANIMATION_PREFIXES = (
    'Animation/', 'AnimSystem/', 'Cutscene/', 'Cutscene_Light/',
)

# This is deliberately NOT a 'safe to remove' list. A runtime reference may
# require even a perfectly mode-specific asset during initial boot.
LOOSE_AUDIO_CANDIDATES = {'sound/orion.pck', 'sound/orion_1.pck'}

# Artwork is a replacement REVIEW target only, never a safe-to-delete list.
# Removing referenced DDS files outright can break rendering and loading.
VISUAL_EXTENSIONS = {'.dds', '.png', '.jpg', '.jpeg', '.tga'}
ARTWORK_HINTS = ('_color', '_diffuse', '_albedo', '_emissive', '_logo',
                 'design_color', 'pattern_color', 'decal_color')
WWE_MARKERS = re.compile(r'(?<![a-z0-9])(wwe|wwf|raw|smackdown|smack_down|nxt|'
                         r'wrestlemania|survivor_series|summerslam|royal_rumble|'
                         r'ecw)(?![a-z0-9])|wwelogo', re.I)


def _visual_review(path: str, folded: str) -> tuple[str, str] | None:
    """Flag only potential visual artwork; preserve all underlying asset data."""
    name = folded.rsplit('/', 1)[-1]
    if Path(name).suffix not in VISUAL_EXTENSIONS:
        return None
    # Normal, mask, roughness, tangent, AO and related maps are structural.
    if any(word in name for word in ('_nrm', '_normal', '_mask', '_roughness',
          '_metal', '_spec', '_ao.', '_height', '_opacity', '_bump', '_gi_')):
        return None
    if not any(word in name for word in ARTWORK_HINTS) and not WWE_MARKERS.search(name):
        return None
    segments = folded.split('/')
    if segments[0] == 'characters' and len(segments) > 3:
        # BaseModel can have alternate attire-named texture folders but those
        # still carry skin, eyes and other essential anatomy textures.
        if 'basemodel' in segments:
            return None
        # Leave base meshes, faces/skin, skeletons and materials in place.
        if any('attire' in segment or 'costume' in segment for segment in segments[2:-1]):
            return ('review:stock_attire_artwork',
                    'Stock wrestler attire graphic: retain mesh/materials and replace only after checking references')
        return None
    if segments[0] == 'cas':
        # Shared generic clothing and tattoos require actual image inspection.
        return None
    if segments[0] == 'logo' and len(segments) > 2:
        return ('review:logo_artwork',
                'Potential stock logo graphic: preserve logo engine, masks and metadata')
    if WWE_MARKERS.search(path):
        return ('review:branded_logo_artwork',
                'Named WWE-branded graphic: potential neutral replacement, not deletion')
    return None


def classify(path: str) -> tuple[str, str]:
    """Conservative classification of path *names*, not runtime requirements."""
    norm = str(path).replace('\\', '/').lstrip('/')
    folded = norm.casefold()
    if norm.startswith('Unresolved/') or not norm:
        return 'unknown', 'Unresolved file identity: protect until identified'
    if folded.startswith(tuple(p.casefold() for p in ANIMATION_PREFIXES)):
        return 'protect', 'Preserve ALL animation and cutscene clips, including Showcase'
    for mode, prefixes in MODE_PREFIXES.items():
        if folded.startswith(tuple(p.casefold() for p in prefixes)):
            return f'candidate:{mode}', 'Dedicated mode path; dependency and load tests still required'
    if folded in LOOSE_AUDIO_CANDIDATES:
        return 'candidate:island_audio', 'Island audio bank candidate; unverified boot dependency'
    visual = _visual_review(norm, folded)
    if visual is not None:
        return visual
    if any(term in folded for term in ('myfaction', 'my_faction', 'showcase', 'orion', 'island')):
        return 'mixed_review', 'Mode name embedded in a shared path: may be reused elsewhere'
    return 'protect', 'Default keep for all remaining modes and shared systems'


def analyze_paths(paths):
    out = collections.defaultdict(lambda: {'files': 0, 'examples': []})
    for path in paths:
        cls, reason = classify(path)
        entry = out[cls]
        entry['files'] += 1
        if len(entry['examples']) < 10:
            entry['examples'].append(path)
    return dict(sorted(out.items()))


def _scan_installed_files(root: Path, on_error=None):
    """Walk the selected install recursively without depending on engine/exe layout.

    Avoid following directory symlinks or reparse-point links. Unreadable files are
    reported as errors by the caller rather than aborting the scan.
    """
    for folder, dirs, files in os.walk(root, followlinks=False, onerror=on_error):
        here = Path(folder)
        dirs[:] = sorted(d for d in dirs if not (here / d).is_symlink())
        for name in sorted(files):
            path = here / name
            if not path.is_symlink():
                yield path


def inspect_game(game_root: str | Path, output: str | Path):
    from engine.cak_native import open_archive
    root = Path(game_root).expanduser().resolve()
    if root.is_file():
        root = root.parent  # Game executable or a CAK selected instead of folder.
    if not root.is_dir():
        raise ValueError('Selected game directory does not exist')
    dest = Path(output).resolve()
    # Do not recursively scan our own reports if user chooses an output inside
    # the game directory (or rescans the same directory).
    dest.mkdir(parents=True, exist_ok=True)
    all_rows = []
    archive_summaries = []
    errors = []
    loose_audio = []
    loose_files = []
    type_counts = collections.Counter()
    type_bytes = collections.Counter()
    installed_bytes = 0
    files_checked = 0
    cak_files = []
    game_exe_present = False
    for path in _scan_installed_files(root, on_error=lambda exc: errors.append({'folder': str(exc.filename or root), 'error': str(exc)[:500]})):
        if path == dest or dest in path.parents:
            continue
        rel = path.relative_to(root).as_posix()
        try:
            size = path.stat().st_size
        except OSError as exc:
            errors.append({'file': rel, 'error': str(exc)[:500]})
            continue
        files_checked += 1
        installed_bytes += size
        ext = path.suffix.lower() or '[no extension]'
        type_counts[ext] += 1
        type_bytes[ext] += size
        if path.name.casefold() == 'wwe2k26_x64.exe':
            game_exe_present = True
        if ext == '.cak':
            cak_files.append(path)
            continue
        cls, reason = classify(rel)
        row = {'path': rel, 'status': cls, 'reason': reason, 'stored_bytes': size, 'extension': ext}
        loose_files.append(row)
        if ext == '.pck':
            loose_audio.append(row)

    # Full catalog of installed files + all entries of every CAK, even archives
    # located in nested game folders; no `engine` or executable prerequisite.
    columns = ['archive', 'entry_id', 'path', 'status', 'proposed_action', 'reason',
               'stored_bytes', 'expanded_bytes', 'resolved', 'hash']
    inventory_path = dest / 'all_game_files.csv'
    review_path = dest / 'review_candidates.csv'
    archive_listing = []
    with inventory_path.open('w', newline='', encoding='utf-8-sig') as all_file, \
         review_path.open('w', newline='', encoding='utf-8-sig') as candidate_file:
        full_writer = csv.DictWriter(all_file, fieldnames=columns)
        review_writer = csv.DictWriter(candidate_file, fieldnames=columns)
        full_writer.writeheader()
        review_writer.writeheader()

        def write_row(row):
            full_writer.writerow(row)
            if row['status'] != 'protect':
                review_writer.writerow(row)

        for item in loose_files:
            cls = item['status']
            write_row({'archive': '', 'entry_id': '', 'path': item['path'],
                'status': cls, 'proposed_action':
                   ('visual_replacement_review' if cls.startswith('review:') else
                    'dependency_review' if cls.startswith('candidate:') or cls == 'mixed_review' else 'keep'),
                'reason': item['reason'], 'stored_bytes': item['stored_bytes'],
                'expanded_bytes': '', 'resolved': 1, 'hash': ''})

        for cak in sorted(cak_files):
            archive_rel = cak.relative_to(root).as_posix()
            try:
                session = open_archive(cak)
            except Exception as exc:
                errors.append({'archive': archive_rel, 'error': str(exc)[:500]})
                continue
            group_counts = collections.Counter()
            stored_totals = collections.Counter()
            for item in session['files']:
                path = item['name']
                cls, reason = classify(path)
                group_counts[cls] += 1
                stored_totals[cls] += max(0, int(item.get('storedSize') or 0))
                row = {'archive': archive_rel, 'entry_id': item['id'], 'path': path,
                    'status': cls, 'proposed_action': ('visual_replacement_review' if cls.startswith('review:')
                        else 'dependency_review' if cls.startswith('candidate:') or cls == 'mixed_review' else 'keep'),
                    'reason': reason, 'stored_bytes': item.get('storedSize', 0),
                    'expanded_bytes': item.get('expandedSize', 0),
                    'resolved': int(bool(item.get('nameResolved'))),
                    'hash': item.get('hash', '')}
                write_row(row)
            archive_summaries.append({'archive': archive_rel, 'archive_bytes': cak.stat().st_size,
                'file_count': session['fileCount'], 'folder_count': session['folderCount'],
                'resolved': session['resolvedNames'], 'classes': dict(group_counts),
                'approximate_stored_bytes_by_class': dict(stored_totals)})
            archive_listing.extend(group_counts.elements())

    group_stats = collections.Counter(archive_listing)
    group_stats.update(x['status'] for x in loose_files)
    report = {
        'purpose': 'READ-ONLY comprehensive game-install inventory and prospective minimum-install candidates; not compatibility proof',
        'scope': 'Preserve all animation, all retained modes and common gameplay, CAS and reusable assets; classify Island/MyFACTION/Showcase and visual-artwork replacements for review',
        'game_root': str(root), 'game_exe_present': game_exe_present,
        'installed_files_checked': files_checked, 'installed_bytes': installed_bytes,
        'file_extensions': {e: {'files': type_counts[e], 'bytes': type_bytes[e]} for e in sorted(type_counts)},
        'cak_archives_checked': len(cak_files), 'archives_read': len(archive_summaries),
        'total_entries': sum(i['file_count'] for i in archive_summaries),
        'loose_files_checked': len(loose_files), 'by_status': dict(group_stats),
        'loose_audio': loose_audio, 'archives': archive_summaries, 'errors': errors,
        'warnings': ([] if cak_files else ['No CAKs found under this folder; loose files were still inventoried. Verify this is the game install root.']) +
                    ([] if len(archive_summaries) == len(cak_files) else ['Some CAKs could not be parsed; see errors.']),
        'reports': ['all_game_files.csv', 'review_candidates.csv', 'archive_mode_report.json'],
        'rules': {
            'preserve_animation': list(ANIMATION_PREFIXES),
            'visual_review_only': ['stock attire color/design textures', 'named WWE-branded artwork', 'logo graphic textures'],
            'visual_replace_requires': ['validated native texture encoding', 'preserved DDS dimensions/format/mips', 'reference verification', 'in-game testing'],
            'never_delete_for_artwork': ['model meshes', 'skeletons', 'materials', 'normal/mask maps', 'metadata', 'shared CAS assets'],
            'candidate_prefixes': {name: list(prefixes) for name, prefixes in MODE_PREFIXES.items()},
        },
        'safety': 'Read-only audit; never delete/modify an existing install. Candidates require isolated runtime dependency tests; CAK members must be repacked with a verified writer.',
    }
    (dest / 'archive_mode_report.json').write_text(json.dumps(report, indent=2), encoding='utf8')
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description='Read-only WWE 2K26 CAK mode-exclusion audit')
    parser.add_argument('--game-dir', required=True, help='Unmodified WWE 2K26 Steam installation')
    parser.add_argument('--output', required=True, help='Destination for JSON and candidate CSV')
    args = parser.parse_args(argv)
    report = inspect_game(args.game_dir, args.output)
    print(json.dumps({'files_scanned': report['installed_files_checked'],
        'archives_read': report['archives_read'], 'entries': report['total_entries'],
        'loose_files': report['loose_files_checked'], 'status': report['by_status'],
        'warnings': report['warnings'], 'errors': report['errors']}, indent=2))


if __name__ == '__main__':
    main()
