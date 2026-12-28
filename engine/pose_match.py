"""Opt-in, on-demand native clip pose compatibility for the Create-a-Move picker.

Only supplied timeline clips and explicitly requested candidate clips are decoded.
No persistent pose index, clip payload cache, or bulk CAK extraction is created.
"""
import base64
import math
import re
from concurrent.futures import ThreadPoolExecutor
from .clip_motion import decode_clip, evaluate_clip

ROLES = ('attacker', 'defender', 'partner', 'opponent2')
MAX_ACTORS = 4
MAX_CANDIDATES = 12
MAX_SOURCE_BASE64 = 48 * 1024 * 1024
MAX_BONES = 512
# Pose matching is a discovery hint, not a hard cut requirement. The authoring
# pipeline blends orientations/translations between compatible clip rigs.
# A score <= 1.5 covers the full bounded pose-distance range for such rigs.
POSE_THRESHOLD = 1.10
MAX_POSE_THRESHOLD = 1.50


def pose_descriptor(raw, frame):
    motion = decode_clip(raw)
    if type(frame) is not int or not 0 <= frame < motion['frame_count']:
        raise ValueError('Timeline pose frame is outside its source clip')
    tracks = evaluate_clip(motion, frame)
    if not 1 <= len(tracks) <= MAX_BONES:
        raise ValueError('Unsupported bone-channel count for pose matching')
    return {
        'bones': sorted(t['hash'] for t in tracks),
        'aux': sorted(ch['id'] for ch in motion['auxiliary_channels']),
        'fps': round(motion['sampling_rate'], 6),
        'pose': {t['hash']: [t['translation'], t['rotation']] for t in tracks},
    }


def last_timeline_poses(actors):
    if not isinstance(actors, dict) or not 1 <= len(actors) <= MAX_ACTORS:
        raise ValueError('Select at least one valid timeline actor')
    result = {}
    for role, value in actors.items():
        if role not in ROLES or not isinstance(value, dict):
            raise ValueError('Invalid timeline actor')
        encoded = value.get('data')
        if not isinstance(encoded, str) or len(encoded) > MAX_SOURCE_BASE64:
            raise ValueError('Timeline clip exceeds the comparison size limit')
        raw = base64.b64decode(encoded, validate=True)
        result[role] = pose_descriptor(raw, value.get('frame'))
    return result


def _validate_signature(descriptor):
    if not isinstance(descriptor, dict) or set(descriptor) != {'bones', 'aux', 'fps', 'pose'}:
        raise ValueError('Invalid pose signature')
    bones, aux, poses = descriptor['bones'], descriptor['aux'], descriptor['pose']
    if not isinstance(bones, list) or not 1 <= len(bones) <= MAX_BONES or not isinstance(aux, list) or not isinstance(poses, dict):
        raise ValueError('Invalid bone-channel signature')
    if len(set(bones)) != len(bones) or set(bones) != set(poses) or len(aux) > 65535:
        raise ValueError('Inconsistent bone-channel signature')
    if any(not isinstance(s, str) or not re.fullmatch('[0-9a-f]{16}', s) for s in bones):
        raise ValueError('Invalid native bone identity')
    if not isinstance(descriptor['fps'], (int, float)) or not math.isfinite(descriptor['fps']):
        raise ValueError('Invalid sampling rate')
    for transform in poses.values():
        if (not isinstance(transform, list) or len(transform) != 2 or
            any(not isinstance(v, list) for v in transform) or
            len(transform[0]) != 3 or len(transform[1]) != 4 or
            any(not isinstance(n, (int, float)) or not math.isfinite(n) for row in transform for n in row)):
            raise ValueError('Invalid sampled pose')


def pose_distance(last, first):
    """Return None if channel layouts differ; otherwise native joint-pose distance.

    The scoring is a browsing heuristic only. The clip builder remains
    responsible for exact per-role bone/aux checks and joint tweening.
    """
    if last['bones'] != first['bones'] or last['aux'] != first['aux'] or abs(last['fps'] - first['fps']) > .001:
        return None
    translations = 0.0
    rotations = 0.0
    for identity in last['bones']:
        pos_a, rot_a = last['pose'][identity]
        pos_b, rot_b = first['pose'][identity]
        translations += math.sqrt(sum((a - b)**2 for a, b in zip(pos_a, pos_b)))
        dot = abs(sum(a * b for a, b in zip(rot_a, rot_b)))
        rotations += 1 - min(1., dot)
    count = len(last['bones'])
    # Rotational error (shortest arc), plus a bounded positional displacement.
    return round(rotations / count + .06 * min(8., translations / count), 5)


def match_native_candidates(assets, candidates, signatures, *, require_defender=True, threshold=POSE_THRESHOLD):
    """Check only the explicitly supplied native branches; never scan the full catalog."""
    from .motion_catalog import read_reference
    if not isinstance(signatures, dict) or 'attacker' not in signatures:
        raise ValueError('Add an attacker timeline part before matching poses')
    if require_defender and 'defender' not in signatures:
        raise ValueError('The timeline needs a defender part before paired pose matching')
    if not isinstance(candidates, list) or len(candidates) > MAX_CANDIDATES:
        raise ValueError('Compare at most 12 displayed candidates at a time')
    if not isinstance(threshold, (int, float)) or not math.isfinite(threshold) or not 0 <= threshold <= MAX_POSE_THRESHOLD:
        raise ValueError('Invalid pose similarity tolerance')
    for role, signature in signatures.items():
        if role not in ROLES:raise ValueError('Unknown timeline actor')
        _validate_signature(signature)
    def match_one(entry):
        if not isinstance(entry, dict) or type(entry.get('index')) is not int:
            raise ValueError('Invalid candidate animation')
        actors = {a['role']: a for a in entry.get('actors', [])}
        required = ['attacker', 'defender'] if require_defender else ['attacker']
        if require_defender:
            required += [r for r in signatures if r not in required and r in actors]
        if any(r not in actors or not actors[r].get('clip') for r in required):
            return dict(index=entry['index'], match=False, reason='Missing required actor clip')
        distances = []
        try:
            for role in required:
                # Pose filter has a short lookup budget. Ordinary Preview / Add
                # still use their full on-demand clip lookup timeout.
                raw, _ = read_reference(assets, actors[role]['clip'], timeout=6)
                distance = pose_distance(signatures[role], pose_descriptor(raw, 0))
                if distance is None:
                    raise ValueError('Different bone channels, auxiliary channels, or sampling rate')
                distances.append(distance)
            score = max(distances)
            return dict(index=entry['index'], match=score <= threshold, distance=score,
                        reason='' if score <= threshold else 'Transition would require more tweening than the chosen tolerance')
        except (ValueError, OSError) as exc:
            return dict(index=entry['index'], match=False, reason=str(exc)[:180])
    # Limit simultaneous CAK reads while ensuring a missing candidate clip does
    # not stall the entire filter page behind every other missing reference.
    with ThreadPoolExecutor(max_workers=min(4, max(1, len(candidates)))) as pool:
        output = list(pool.map(match_one, candidates))
    return dict(rows=output, checked=len(output), matches=sum(r['match'] for r in output))
