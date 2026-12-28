"""Non-mutating MDL/MCD diagnostic, not a mesh decoder.

WWE 2K native mesh structures are versioned and must not be inferred from an
extension alone. Original binary can be transferred byte-for-byte.
"""
import hashlib
import re
from pathlib import Path


def inspect(data, filename):
    ext=Path(str(filename).replace('\\','/')).suffix.lower()
    if ext not in ('.mdl','.mcd'):raise ValueError('Select an original WWE 2K .mdl or .mcd')
    if not isinstance(data,bytes) or not 16<=len(data)<=256*1024*1024:
        raise ValueError('Native model must be between 16 bytes and 256 MiB')
    head=data[:128]
    magic=head[:4]
    return {'file':Path(filename).name,'format':ext[1:].upper(),'bytes':len(data),
            'sha256':hashlib.sha256(data).hexdigest(),'magic_hex':magic.hex(),
            'magic_ascii':''.join(chr(n) if 32<=n<127 else '.' for n in magic),
            'first_64_bytes_hex':data[:64].hex(),
            'ascii_signature_candidates':[m.group(0).decode('ascii','replace') for m in re.finditer(rb'[A-Za-z][\x20-\x7e]{3,15}',head)][:12],
            'native_decode':False,'native_encode':False,'conversion_available':False,
            'note':'Diagnostic only. A verified WWE 2K version-specific mesh decoder and corresponding native writer are required before a conversion can be advertised.'}
