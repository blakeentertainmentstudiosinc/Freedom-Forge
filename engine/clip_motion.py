"""WWE 2K26 native segmented motion decoder. Pure Python; no game EXE at runtime.

Reconstructed from the .clips loader at 0x141556630 and evaluators at
0x14155E540, 0x14155E7B0, 0x14155F0F0 and 0x14155ECC0. Conformance vectors
come from the isolated original evaluator, not from this implementation.
"""
from __future__ import annotations

import bisect
import math
import struct
from .native_clips import skeleton_map, MAX_SIZE

DECODER = 'wwe26-segmented-quantized-v1'
MAX_SAMPLES = 1_000_000
MAX_FRAMES = 65535
MAX_AUXILIARY = 65535
QUAT_COEFFICIENTS = (0.9223620295524597, -2.3059051036834717,
                    2.8912253379821777, -2.030932903289795,
                    0.5227404832839966, 0.0002550582867115736)


def section_map(raw):
    """Native vector fixup order, including alignment of the auxiliary ID array."""
    ids = skeleton_map(raw)
    if len(raw) > MAX_SIZE:
        raise ValueError('Clip exceeds 128 MiB')
    counts = {}
    for name, off in [('auxiliary', 0x38), ('interpolation_mask', 0x60),
                      ('descriptor', 0x78), ('packed_word', 0x90)]:
        a, b = struct.unpack_from('<II', raw, off)
        if a != b:
            raise ValueError('Inconsistent '+name+' vector counts')
        counts[name] = a
    n = ids['bone_count']; aux = counts['auxiliary']
    if aux > MAX_AUXILIARY or counts['descriptor'] != n*6+aux:
        raise ValueError('Invalid native channel count')
    at = ids['table_end']
    aux_start = at; aux_end = at+4*aux
    mask_start = (aux_end+7)&~7
    mask_end = mask_start+8*counts['interpolation_mask']
    descriptor_start = mask_end
    descriptor_end = descriptor_start+8*counts['descriptor']
    packed_end = descriptor_end+8*counts['packed_word']
    if packed_end != len(raw):
        raise ValueError('Native section lengths do not match the clip size')
    return dict(ids=ids, counts=counts, auxiliary_start=aux_start,
                auxiliary_end=aux_end, interpolation_mask_start=mask_start,
                interpolation_mask_end=mask_end, descriptor_start=descriptor_start,
                descriptor_end=descriptor_end, packed_start=descriptor_end,
                packed_end=packed_end)


class BitReader:
    """Least-significant-bit first, across little-endian 64-bit words."""
    def __init__(self, raw, limit=None):
        if len(raw)%8:
            raise ValueError('Unaligned native bitstream')
        self.words = struct.unpack('<'+'Q'*(len(raw)//8), raw)
        self.limit = len(raw)*8 if limit is None else limit
        if not 0 <= self.limit <= len(raw)*8:
            raise ValueError('Invalid bitstream bound')
        self.at = 0

    def read(self, width):
        if type(width) is not int or not 0 <= width <= 32:
            raise ValueError('Unsupported native value width')
        if self.at+width > self.limit:
            raise ValueError('Truncated packed motion stream')
        if width == 0:
            return 0
        word, shift = divmod(self.at, 64)
        value = self.words[word] >> shift
        if shift+width > 64:
            value |= self.words[word+1] << (64-shift)
        self.at += width
        return value & ((1 << width)-1)


def timing_width(stride):
    # Native LUT at 0x143B041A0: ceil(log2(C(stride+2, 2))).
    return (((stride+2)*(stride+1)//2)-1).bit_length()


def timing_pair(code):
    # Native LUT at 0x143B042A0, ordered (1,2), (1,3), (2,3), ...
    second = 2
    while code >= second-1:
        code -= second-1
        second += 1
    return code+1, second


def exponential_quaternion(values):
    """Stored rotation vector is quaternion log (axis times half-angle)."""
    angle = math.sqrt(sum(x*x for x in values))
    scale = math.sin(angle)/angle if angle > 1e-12 else 1.0
    return [x*scale for x in values]+[math.cos(angle)]


def interpolate_quaternion(a, b, alpha):
    """Game's shortest-arc, polynomial-corrected normalized interpolation."""
    dot = sum(x*y for x, y in zip(a, b))
    if dot < 0:
        a = [-x for x in a]
    correction = QUAT_COEFFICIENTS[0]
    for coefficient in QUAT_COEFFICIENTS[1:]:
        correction = correction*alpha+coefficient
    alpha += (1-abs(dot))*correction
    value = [x+(y-x)*alpha for x, y in zip(a, b)]
    norm = math.sqrt(sum(x*x for x in value))
    if norm < 1e-12:
        raise ValueError('Degenerate native rotation')
    return [x/norm for x in value]


def _descriptor(raw, offset):
    exponent, width, reserved, base = struct.unpack_from('<bBHf', raw, offset)
    if reserved or width > 24 or not math.isfinite(base) or abs(base) > 1e6:
        raise ValueError('Unsupported or nonfinite motion descriptor')
    if width and not -32 <= exponent <= 16:
        raise ValueError('Unsupported motion quantization exponent')
    return exponent, width, base


def _read_group(bits, descriptors, frames, budget, rotation=False):
    start = bits.at
    width = sum(d[1] for d in descriptors)
    runs = []; covered = 0
    if width:
        while covered < frames:
            constant = bool(bits.read(1)); explicit = bits.read(1)
            length = bits.read(16) if explicit else frames-covered
            if length < 1 or length > frames-covered or len(runs) >= 15:
                raise ValueError('Invalid native motion segment')
            runs.append(dict(first=covered, length=length, constant=constant))
            covered += length
        stride = bits.read(8)
    else:
        stride = 0
    twidth = timing_width(stride)
    sparse = stride*width > twidth
    span = stride+3
    samples = 0
    for run in runs:
        length = run['length']
        run['sample'] = samples
        if sparse and not run['constant']:
            pairs = [timing_pair(bits.read(twidth))
                     for _ in range((length+span-1)//span)]
            if any(b > stride+2 for a, b in pairs):
                raise ValueError('Invalid sparse timing code')
            run['timing'] = pairs
        else:
            run['timing'] = []
        qty = (1 if run['constant'] else
               3*(length//span)+min(length%span, 3) if sparse else length)
        samples += qty
    if samples > budget[0]:
        raise ValueError('Clip decoded-sample budget exceeded')
    budget[0] -= samples
    payload = bits.at
    values = []
    for _ in range(samples):
        value = [math.ldexp(bits.read(w), exp)+base for exp, w, base in descriptors]
        if any(not math.isfinite(x) or abs(x) > 1e6 for x in value):
            raise ValueError('Unreasonable native motion value')
        values.append(exponential_quaternion(value) if rotation else value)
    base = [d[2] for d in descriptors]
    return dict(start_bit=start, end_bit=bits.at, payload_bit=payload, width=width,
                stride=stride, sparse=sparse, runs=runs,
                run_starts=[r['first'] for r in runs], samples=values,
                base=exponential_quaternion(base) if rotation else base)


def evaluate_track(track, frame, *, rotation=False):
    if not track['width']:
        return list(track['base'])
    whole = math.floor(frame); fraction = frame-whole
    index = bisect.bisect_right(track['run_starts'], whole)-1
    if index < 0:
        raise ValueError('Frame outside native segments')
    run = track['runs'][index]; local = whole-run['first']
    if local >= run['length']:
        raise ValueError('Frame outside native segments')
    sample = run['sample']
    if run['constant']:
        alpha = fraction if local+1 >= run['length'] else 0.0
    elif not track['sparse']:
        sample += local; alpha = fraction
    else:
        span = track['stride']+3
        block, local = divmod(local, span)
        remaining = min(run['length']-block*span, span)
        first, second = run['timing'][block]
        second = min(second, remaining)
        sample += block*3
        if local < first:
            alpha = (local+fraction)/first
        elif local < second:
            sample += 1; alpha = (local-first+fraction)/(second-first)
        else:
            sample += 2; alpha = (local-second+fraction)/(remaining-second)
    values = track['samples']
    if not 0 <= sample < len(values) or alpha < 0 or alpha > 1:
        raise ValueError('Invalid native sample interval')
    a = values[sample]
    if alpha == 0:
        return list(a)
    if sample+1 >= len(values):
        raise ValueError('Missing native interpolation endpoint')
    b = values[sample+1]
    return (interpolate_quaternion(a, b, alpha) if rotation else
            [x+(y-x)*alpha for x, y in zip(a, b)])


def decode_clip(raw):
    sections = section_map(raw)
    frames = struct.unpack_from('<I', raw, 0x44)[0]
    fps = struct.unpack_from('<f', raw, 0x0c)[0]
    if not 1 <= frames <= MAX_FRAMES or not math.isfinite(fps) or not 0 < fps <= 1000:
        raise ValueError('Invalid native clip timebase')
    n = sections['ids']['bone_count']; aux = sections['counts']['auxiliary']
    descriptors = [_descriptor(raw, sections['descriptor_start']+i*8)
                   for i in range(n*6+aux)]
    data = raw[sections['packed_start']:]
    skeletal_end = struct.unpack_from('<I', raw, 0x9c)[0]
    bits = BitReader(data, skeletal_end); tracks = []; budget = [MAX_SAMPLES]
    for i, bone_hash in enumerate(sections['ids']['ids']):
        t = _read_group(bits, descriptors[i*6:i*6+3], frames, budget)
        r = _read_group(bits, descriptors[i*6+3:i*6+6], frames, budget, True)
        tracks.append(dict(hash=bone_hash, translation=t, rotation=r))
    if bits.at != skeletal_end:
        raise ValueError('Skeletal decoder did not reach the declared end bit')
    # Auxiliary channels are dense scalar tracks after the skeletal end marker.
    auxiliary = []; end = skeletal_end
    for i, (exp, width, base) in enumerate(descriptors[n*6:]):
        code = struct.unpack_from('<I', raw, sections['auxiliary_start']+i*4)[0]
        auxiliary.append(dict(id=f'{code:08x}', exponent=exp, width=width,
                              base=base, start_bit=end))
        end += width*frames
    allocated = len(data)*8
    if end > allocated or allocated-end > 63:
        raise ValueError('Auxiliary stream does not reconcile with the packed allocation')
    masks = struct.unpack_from('<'+'Q'*sections['counts']['interpolation_mask'],
                               raw, sections['interpolation_mask_start'])
    no_interpolation = [i for i in range(frames) if i//64 < len(masks)
                        and (masks[i//64] >> (i%64)) & 1]
    marker = struct.unpack_from('<I', raw, 0x98)[0]
    if marker not in [0, skeletal_end]+[t['translation']['start_bit'] for t in tracks]:
        raise ValueError('Invalid root-motion stream marker')
    motion = dict(decoder=DECODER, clip_id=f'{struct.unpack_from("<Q", raw)[0]:016x}',
                  frame_count=frames, sampling_rate=fps, duration=(frames-1)/fps,
                  tracks=tracks, auxiliary_channels=auxiliary,
                  disabled_interpolation_frames=no_interpolation,
                  root_channel_index=struct.unpack_from('<I', raw, 0x40)[0],
                  root_start_bit=marker, skeletal_end_bit=skeletal_end,
                  consumed_bits=end, allocated_bits=allocated, padding_bits=allocated-end,
                  motion_decoded=True, keyframes_decoded=True, playback_ready=True,
                  quaternion_interpolation='native polynomial normalized shortest arc',
                  scalar_channels_decoded=True)
    # Check every integer endpoint once; catches malformed sparse terminal spans.
    # This is bounded by the same decoded sample budget, not a memory expansion.
    for track in tracks:
        for key in ('translation', 'rotation'):
            t = track[key]
            for run in t['runs']:
                for f in (run['first'], run['first']+run['length']-1):
                    evaluate_track(t, f, rotation=key=='rotation')
    return motion


def evaluate_clip(motion, frame):
    if isinstance(frame, bool) or not isinstance(frame, (int, float)) or not math.isfinite(frame):
        raise ValueError('Invalid playback position')
    frame = min(max(float(frame), 0), motion['frame_count']-1)
    if math.floor(frame)+1 in motion['disabled_interpolation_frames']:
        frame = math.floor(frame)
    return [dict(hash=t['hash'], translation=evaluate_track(t['translation'], frame),
                 rotation=evaluate_track(t['rotation'], frame, rotation=True))
            for t in motion['tracks']]


def evaluate_auxiliary(raw, motion, frame):
    frame = min(max(float(frame), 0), motion['frame_count']-1)
    if not math.isfinite(frame):
        raise ValueError('Invalid scalar playback position')
    if math.floor(frame)+1 in motion['disabled_interpolation_frames']:
        frame = math.floor(frame)
    bits = BitReader(raw[section_map(raw)['packed_start']:])
    whole = math.floor(frame); alpha = frame-whole; result = []
    for channel in motion['auxiliary_channels']:
        bits.at = channel['start_bit']+channel['width']*whole
        a = math.ldexp(bits.read(channel['width']), channel['exponent'])+channel['base']
        if alpha:
            b = math.ldexp(bits.read(channel['width']), channel['exponent'])+channel['base']
            a += (b-a)*alpha
        result.append(a)
    return result


def optional_playback(raw, rig):
    """Unknown/corrupt layouts leave controls disabled and preserve inspection."""
    try:
        motion = decode_clip(raw)
        bones = {b['hash']:b for b in rig['bones']}
        for track in motion['tracks']:
            bone = bones.get(track['hash'])
            track['bone_index'] = bone['index'] if bone else None
            track['bone_name'] = bone['name'] if bone else None
        motion['matched_bones'] = sum(t['bone_index'] is not None for t in motion['tracks'])
        motion['unmatched_bones'] = len(motion['tracks'])-motion['matched_bones']
        motion['rig'] = rig
        motion['playback_ready'] = motion['matched_bones'] > 0
        motion['note'] = ('Native skeletal tracks decoded. Unmatched tracks are excluded from this rig. '
                          'Auxiliary scalars are available to the decoder; facial meshes and in-game IK are not rendered.')
        return motion
    except (ValueError, OverflowError, struct.error) as exc:
        return dict(decoder=DECODER, motion_decoded=False, playback_ready=False,
                    reason=str(exc)[:240])
