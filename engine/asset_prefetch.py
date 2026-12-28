"""Prepare only essential live workshop data; catalog other game sources on demand.

The CAK directory scan discovers workshop JSFB names without decompressing them.
The main wwe.adefs and CAMMoveData.jsfb are the only startup paths discovered.
Their payloads are persisted by GameAssets.cak_download_entry when loaded.
Other named JSFBs (including PropsSet variants) are persisted on first access;
clips stay on demand, without automatic payload caching.
"""
from pathlib import Path
import threading
from .workshops import matching_families
from .original_sources import original_location

MAX_BYTES = 96 * 1024 * 1024
STARTUP_JSFB = frozenset({'cammovedata.jsfb'})
STARTUP_ADEF = 'wwe.adefs'


def forge_uses(path):
    """Is this a recognized workshop asset (not necessarily eagerly extracted)?"""
    name = str(path).replace('\\', '/').rsplit('/', 1)[-1].casefold()
    return (name == STARTUP_ADEF or
            name in {'cammovedata.jsfb', 'skel_male_std.jsfb', 'skel_female_std.jsfb'} or
            bool(matching_families(name)))


def startup_required(path):
    """Payloads required at startup; all other files are catalog-only."""
    name = str(path).replace('\\', '/').rsplit('/', 1)[-1].casefold()
    return name in STARTUP_JSFB or name == STARTUP_ADEF


def source_priority(row):
    """For an original backup use one authentic game source per native path.

    Multiple base/mod CAKs commonly contain the same JSFB. Registering all of
    them as pristine originals caused spurious 'different original sources share
    this native path' errors, sometimes dozens at startup.
    """
    archive = str(row.get('archive', '')).replace('\\', '/')
    name = str(row['path']).replace('\\', '/')
    original = original_location(archive) and original_location(name)
    return (not original,
            row.get('source') == 'loose',
            Path(archive).name.casefold() != 'bakedfile03.cak',
            len(archive), archive.casefold(), name.casefold(), row.get('id', -1))


class AssetPrefetch:
    def __init__(self, assets):
        self.assets = assets
        self.serial = 0
        self.state = {'phase': 'idle', 'stage': 'idle', 'completed': 0,
                      'total': 0, 'reused': 0, 'extracted': 0, 'failed': 0,
                      'errors': [], 'current': ''}

    def start(self):
        a = self.assets
        game_path = a.manager.db['game_path']
        self.serial += 1
        serial, generation = self.serial, a.generation
        # Discover just the startup sources; loading them stores verified originals once.
        with a.catalog.connect() as db:
            all_rows = [dict(zip(('archive', 'id', 'path', 'bytes', 'compressed'), r), source='cak')
                        for r in db.execute('SELECT archive,id,path,bytes,compressed FROM entries WHERE extractable=1 AND (lower(path) LIKE ? OR lower(path) LIKE ?)',
                                            ('%wwe.adefs', '%cammovedata.jsfb'))
                        if startup_required(r[2])]
            all_rows += [dict(source='loose',path=r[0],bytes=r[1],archive='',id=-1,compressed=False)
                         for r in db.execute('SELECT path,bytes FROM loose WHERE lower(path) LIKE ? OR lower(path) LIKE ?',
                                             ('%wwe.adefs', '%cammovedata.jsfb'))
                         if startup_required(r[0])]
        # The catalog may contain multiple copies from base files and installed
        # mods. Discover only one base source for each native destination path.
        rows_by_path = {}
        for row in sorted(all_rows, key=source_priority):
            rows_by_path.setdefault(Path(str(row['path']).replace('\\','/')).name.casefold(), row)
        rows = sorted(rows_by_path.values(), key=lambda r:
                      (str(r['path']).casefold().endswith('.adefs'), source_priority(r)))
        state = {'phase': 'running', 'stage': 'jsfb', 'completed': 0,
                 'total': len(rows), 'reused': 0, 'extracted': 0,
                 'failed': 0, 'errors': [], 'current': '',
                 'duplicate_core_sources_skipped': max(0, len(all_rows)-len(rows)),
                 'policy': 'catalog discovery; startup core sources cached when loaded; other JSFBs cached on demand; clips not cached'}
        self.state = state

        def work():
            for row in rows:
                if serial != self.serial or generation != a.generation:
                    return
                state['stage'] = 'adef' if str(row['path']).casefold().endswith('.adefs') else 'jsfb'
                state['current'] = row['path']
                try:
                    # Discovery itself reads only catalog entries and CAK metadata.
                    # The consumer loads/caches the original only when needed.
                    if row['source'] == 'cak':
                        a.path(row['archive']).stat()
                    else:
                        a.path(row['path']).stat()
                except (ValueError, OSError, IndexError, OverflowError) as exc:
                    state['failed'] += 1
                    if len(state['errors']) < 30:
                        state['errors'].append({'path': row['path'], 'archive': row['archive'], 'error': str(exc)[:300]})
                state['completed'] += 1
            if serial != self.serial or generation != a.generation:
                return
            state['current'] = ''
            state['stage'] = 'ready'
            state['phase'] = 'partial' if state['failed'] else 'ready'
            callback=getattr(a,'on_workshop_sources_ready',None)
            if callable(callback):callback(generation)
            # Startup loads CAM and main ADEF next; clip locations are cataloged
            # after the ADEF is ready, and clip payloads remain on demand.

        threading.Thread(target=work, daemon=True, name='ForgeWorkshopSources').start()
        return dict(state)
