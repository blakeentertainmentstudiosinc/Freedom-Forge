"""Lossless user-facing export labels. Never use these as game injection targets."""
import re
import hashlib
from pathlib import Path


def safe_label(value, fallback='Unresolved name'):
    """Clean filename display text without inventing a game definition name."""
    label=re.sub(r'[<>:"/\\|?*\x00-\x1f]+', ' ', str(value or '')).strip(' .')
    label=re.sub(r'\s+', ' ', label)
    return (label[:96].strip(' .') or fallback)


def adef_copy_name(source):
    """One ADEF project is one native file; it is not a single definition ID."""
    filename=Path(str(source or 'wwe.adefs').replace('\\','/')).name
    if not filename.lower().endswith('.adefs'):
        filename='wwe.adefs'
    stem=filename[:-6]
    if not stem.lower().endswith('_forge'):
        stem += '_FORGE'
    return safe_label(stem,'wwe_FORGE') + '.adefs'


def path_display_name(path):
    """Readable category from the original path; numeric CAS paths are *folder* IDs."""
    parts=str(path or '').replace('\\','/').split('/')
    if len(parts)>=4 and parts[0].casefold()=='cas' and parts[2].isdigit():
        return safe_label(parts[1].replace('_',' ')+' CAS asset folder '+parts[2])
    stem=Path(parts[-1]).stem if parts else ''
    return safe_label(stem.replace('_',' '),'Unresolved asset')


def descriptive_filename(original, *, cak_entry=None, definition_id=None, human_name=None,
                         source_path=None, content_digest=None):
    """Use the *actual* CAK file name. CAK entry indices are not definition IDs."""
    name=Path(str(original).replace('\\','/')).name
    if not name or name in ('.','..'):
        raise ValueError('An original CAK file name is required')
    if cak_entry is not None and definition_id is not None:
        raise ValueError('CAK entry and definition ID describe different identities')
    if cak_entry is not None:
        if type(cak_entry) is not int or cak_entry < 0:raise ValueError('Invalid CAK entry index')
        ident='CAK entry ' + str(cak_entry)
    elif definition_id is not None:
        if type(definition_id) is not int or definition_id < 0:raise ValueError('Invalid definition ID')
        ident='Definition ' + str(definition_id)
    elif source_path:
        from engine.bxml import fnv1a64
        normalized=str(source_path).replace('\\','/').strip('/')
        if not normalized or normalized.startswith('../') or '/..' in normalized:
            raise ValueError('Invalid original source path')
        ident='Path hash '+format(fnv1a64(normalized.lower()),'016x')
    elif content_digest:
        if not re.fullmatch(r'[a-fA-F0-9]{64}',str(content_digest)):
            raise ValueError('Content digest must be a SHA-256 hex value')
        ident='SHA256 '+content_digest[:16].lower()
    else:
        ident='File (no definition ID)'
    suffix=Path(name).suffix
    stem=name[:-len(suffix)] if suffix else name
    desc=safe_label(human_name or path_display_name(source_path or original))
    return safe_label(stem) + ' [' + ident + ' - ' + desc + ']' + suffix
