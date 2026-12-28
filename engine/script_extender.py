"""WWE 2K26 script extender: live editing of known game values.

This is Forge's Live systems page. It replaced the read-only memory scanner
(engine/live_systems.py, removed in 0.9.9.9.7+). It WRITES to the running game,
but only to values whose location was worked out from the
game's own code (resources/script_extender/extender.json): each wrestler's
stamina, three health layers and stamina multipliers, and the 165 option values
of the settings object. It refuses to do anything when the running game is a
different build from the one those offsets were made for.

It also manages the extender plugin (resources/script_extender/wwe26_extender.dll,
installed as Plugins/wwe26_extender.dlp so the CakeHook loader starts it with the
game) and the list of director actions the plugin's block_actions.lua switches
off (Scripts/blocked_actions.txt, re-read by the plugin about once a second).

Nothing here attaches a debugger, sets breakpoints or changes game code.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
import struct
import threading
import time
from pathlib import Path

GAME_EXE = 'wwe2k26_x64.exe'
PLUGIN = 'wwe26_extender.dlp'
DISABLED_SCRIPTS = 'disabled_scripts.txt'
HOOKS_STATUS = 'hooks_status.json'
MODULE_NAMES = ('wwe26_extender.dlp', 'wwe26_extender.dll')
MAX_SLOTS = 8
# field -> (minimum, maximum)
FIELDS = {'stamina': (0.0, 1000.0), 'health1': (0.0, 100.0), 'health2': (0.0, 100.0), 'health3': (0.0, 100.0),
          'recovery': (0.0, 10.0), 'drain': (0.0, 10.0)}
KINDS = {'i8': ('<b', -128, 127), 'u8': ('<B', 0, 255), 'u32': ('<I', 0, 0xFFFFFFFF)}
LOCK_INTERVAL = 0.05


class _Process:
    """The game process, opened for reading and writing memory."""

    def __init__(self):
        if os.name != 'nt':
            raise ValueError('The script extender is available only on Windows.')
        import ctypes
        from ctypes import wintypes
        self.c = ctypes
        self.k = ctypes.WinDLL('kernel32', use_last_error=True)

        class PROCESSENTRY32W(ctypes.Structure):
            _fields_ = [('dwSize', wintypes.DWORD), ('cntUsage', wintypes.DWORD), ('th32ProcessID', wintypes.DWORD),
                        ('th32DefaultHeapID', ctypes.c_size_t), ('th32ModuleID', wintypes.DWORD),
                        ('cntThreads', wintypes.DWORD), ('th32ParentProcessID', wintypes.DWORD),
                        ('pcPriClassBase', wintypes.LONG), ('dwFlags', wintypes.DWORD),
                        ('szExeFile', wintypes.WCHAR * 260)]

        class MODULEENTRY32W(ctypes.Structure):
            _fields_ = [('dwSize', wintypes.DWORD), ('th32ModuleID', wintypes.DWORD), ('th32ProcessID', wintypes.DWORD),
                        ('GlblcntUsage', wintypes.DWORD), ('ProccntUsage', wintypes.DWORD),
                        ('modBaseAddr', ctypes.c_void_p), ('modBaseSize', wintypes.DWORD),
                        ('hModule', ctypes.c_void_p), ('szModule', wintypes.WCHAR * 256),
                        ('szExePath', wintypes.WCHAR * 260)]

        self.PEntry, self.MEntry = PROCESSENTRY32W, MODULEENTRY32W
        k = self.k
        k.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
        k.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
        for name, entry in (('Process32FirstW', PROCESSENTRY32W), ('Process32NextW', PROCESSENTRY32W),
                            ('Module32FirstW', MODULEENTRY32W), ('Module32NextW', MODULEENTRY32W)):
            getattr(k, name).argtypes = [ctypes.c_void_p, ctypes.POINTER(entry)]
            getattr(k, name).restype = wintypes.BOOL
        k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        k.OpenProcess.restype = ctypes.c_void_p
        k.CloseHandle.argtypes = [ctypes.c_void_p]
        for name in ('ReadProcessMemory', 'WriteProcessMemory'):
            getattr(k, name).argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t,
                                         ctypes.POINTER(ctypes.c_size_t)]
            getattr(k, name).restype = wintypes.BOOL
        self.handle = None
        self.pid = None
        self.base = 0
        self.modules = ()

    def _snapshot(self, flags, pid, entry_type, first, step):
        snap = self.k.CreateToolhelp32Snapshot(flags, pid)
        if not snap or snap == self.c.c_void_p(-1).value:
            return
        try:
            entry = entry_type()
            entry.dwSize = self.c.sizeof(entry)
            ok = first(snap, self.c.byref(entry))
            while ok:
                yield entry
                ok = step(snap, self.c.byref(entry))
        finally:
            self.k.CloseHandle(snap)

    def find_pid(self):
        for entry in self._snapshot(0x2, 0, self.PEntry, self.k.Process32FirstW, self.k.Process32NextW):
            if entry.szExeFile.lower() == GAME_EXE:
                return int(entry.th32ProcessID)
        return None

    def read_modules(self):
        """(name, base) of every module; the first is the game exe."""
        found = [(e.szModule.lower(), int(e.modBaseAddr or 0))
                 for e in self._snapshot(0x8 | 0x10, self.pid, self.MEntry, self.k.Module32FirstW, self.k.Module32NextW)]
        self.modules = tuple(name for name, _ in found)
        for name, base in found:
            if name == GAME_EXE:
                self.base = base
        return found

    def open(self):
        """Open (or keep) the running game. Returns its pid, or None when it is not running."""
        pid = self.find_pid()
        if not pid:
            self.close()
            return None
        if self.handle is not None and pid == self.pid:
            return pid
        self.close()
        # query information, read, write, and the operation right writing needs
        handle = self.k.OpenProcess(0x400 | 0x10 | 0x20 | 0x8, False, pid)
        if not handle:
            raise ValueError('Windows denied access to the WWE 2K26 process.')
        self.handle, self.pid = handle, pid
        self.read_modules()
        return pid

    def close(self):
        if self.handle is not None:
            self.k.CloseHandle(self.handle)
        self.handle, self.pid, self.base, self.modules = None, None, 0, ()

    def read(self, address, size):
        if self.handle is None or not 0x10000 <= address < 0x800000000000:
            return None
        buf = self.c.create_string_buffer(size)
        got = self.c.c_size_t()
        if not self.k.ReadProcessMemory(self.handle, self.c.c_void_p(address), buf, size, self.c.byref(got)) \
                or got.value != size:
            return None
        return buf.raw

    def write(self, address, raw):
        if self.handle is None or not 0x10000 <= address < 0x800000000000:
            return False
        done = self.c.c_size_t()
        return bool(self.k.WriteProcessMemory(self.handle, self.c.c_void_p(address), raw, len(raw),
                                              self.c.byref(done))) and done.value == len(raw)

    def value(self, address, fmt):
        raw = self.read(address, struct.calcsize(fmt))
        return None if raw is None else struct.unpack(fmt, raw)[0]


class ScriptExtender:
    def __init__(self, folder):
        self.folder = Path(folder).resolve()
        self.scripts = self.folder / 'Scripts'
        self.lock = threading.RLock()
        self.proc = None
        self.locks = {}                      # (slot, field) -> value held in place
        self._hook_users = {}                # script file name -> (file time, asks for hooks)
        self._descriptions = {}              # script file name -> (mtime, description)
        self.thread = None
        self.stop = threading.Event()
        self.error = None
        try:
            data = json.loads((self.folder / 'extender.json').read_text(encoding='utf-8'))
            self.off = data['offsets']
            self.image_base = data['image_base']
            self.build = data['build_timestamp']
            self.options = {o['name']: o for o in data['options']}
            self.dll_sha256 = data['sha256']['wwe26_extender.dll']
            actions = json.loads((self.scripts / 'data' / 'director_actions.json').read_text(encoding='utf-8'))
            self.actions = sorted(
                ({'name': a['name'],
                  'group': 'general' if a.get('group', '').startswith('#') else a.get('group', '').lower(),
                  'args': ', '.join(x.get('kind', '?') + ('?' if x.get('optional') else '') for x in a.get('args', []))}
                 for a in actions.values() if a.get('name')), key=lambda a: (a['group'], a['name']))
        except (OSError, ValueError, KeyError) as exc:
            self.off, self.options, self.actions, self.build, self.image_base, self.dll_sha256 = {}, {}, [], None, 0, ''
            self.error = 'Script extender resources are missing or damaged: %s' % exc

    # ── the game process ────────────────────────────────────────────────────
    def _open(self):
        """The opened process when the game is running the expected build, else None."""
        if self.error:
            raise ValueError(self.error)
        if self.proc is None:
            self.proc = _Process()
        if not self.proc.open() or not self.proc.base:
            return None
        return self.proc if self._build_ok() else None

    def _build_ok(self):
        p = self.proc
        pe = p.value(p.base + 0x3C, '<I')
        if pe is None or p.value(p.base + pe, '<I') != 0x4550:
            return False
        return p.value(p.base + pe + 8, '<I') == self.build

    def _va(self, name):
        return self.proc.base + (self.off[name] - self.image_base)

    def _settings(self):
        p = self.proc
        obj = p.value(self._va('SETTINGS_ptr'), '<Q') or 0
        # make sure the whole object is there, up to the last option byte
        last = max((o['offset'] for o in self.options.values()), default=0x83F)
        return obj if obj and p.read(obj, 1) is not None and p.read(obj + last, 1) is not None else 0

    def _wrestler(self, slot):
        return self.proc.value(self._va('WRESTLER_array') + 8 * slot, '<Q') or 0

    def _objects(self, slot):
        """(stamina object, health object) for a slot, or (0, 0). The stamina object must
        point back at its wrestler, so a half-torn-down match cannot hand back a stale one."""
        p, w = self.proc, self._wrestler(slot)
        if not w:
            return 0, 0
        vitality = p.value(w + self.off['W_vitality'], '<Q') or 0
        if not vitality:
            return 0, 0
        stamina = p.value(vitality + self.off['VIT_stamina_obj'], '<Q') or 0
        if not stamina or p.value(stamina + self.off['STAM_owner'], '<Q') != w:
            return 0, 0
        return stamina, p.value(vitality + self.off['VIT_health_obj'], '<Q') or 0

    def _field_address(self, slot, field):
        stamina, health = self._objects(slot)
        if field == 'stamina':
            return stamina and stamina + self.off['STAM_current']
        if field == 'recovery':
            return stamina and stamina + self.off['STAM_recovery_mult']
        if field == 'drain':
            return stamina and stamina + self.off['STAM_drain_mult']
        return health and health + self.off['HEALTH_layer1'] + 4 * (int(field[-1]) - 1)

    def _write_field(self, slot, field, value):
        address = self._field_address(slot, field)
        return bool(address) and self.proc.write(address, struct.pack('<f', value))

    def _wrestlers(self):
        rows = []
        for slot in range(MAX_SLOTS):
            stamina, health = self._objects(slot)
            if not stamina:
                continue
            raw = self.proc.read(stamina + self.off['STAM_current'], 16)
            if raw is None:
                continue
            current, _, recovery, drain = struct.unpack('<4f', raw)
            row = {'slot': slot, 'stamina': round(current, 1), 'recovery': round(recovery, 2), 'drain': round(drain, 2)}
            layers = self.proc.read(health + self.off['HEALTH_layer1'], 12) if health else None
            if layers is not None:
                for i, v in enumerate(struct.unpack('<3f', layers)):
                    row['health%d' % (i + 1)] = round(v, 1)
            rows.append({k: (v if isinstance(v, int) or math.isfinite(v) else 0) for k, v in row.items()})
        return rows

    # ── status ──────────────────────────────────────────────────────────────
    def status(self, game_path=None):
        with self.lock:
            out = {'available': os.name == 'nt' and not self.error, 'error': self.error, 'running': False,
                   'build_ok': False, 'loaded': False, 'pid': None, 'wrestlers': [],
                   'locks': ['%d:%s' % key for key in sorted(self.locks)], 'blocked': sorted(self.blocked()),
                   'scripts': self.script_list(),
                   'scripts_folder': str(self.scripts)}
            out.update(self._install_state(game_path))
            if not out['available']:
                return out
            try:
                proc = self._open()
            except ValueError as exc:
                out['error'] = str(exc)
                return out
            out['running'] = self.proc.pid is not None
            out['pid'] = self.proc.pid
            if proc is None:
                if out['running']:
                    out['error'] = 'This game build is not the one the extender was made for; live editing is off.'
                return out
            out['build_ok'] = True
            proc.read_modules()
            out['loaded'] = any(name in MODULE_NAMES for name in proc.modules)
            if out['loaded']:
                out['scripts'] = self.script_list(self._live_hooks(out['pid']))
            out['settings_ready'] = bool(self._settings())
            out['wrestlers'] = self._wrestlers()
            return out

    def catalog(self):
        return {'actions': self.actions,
                'options': [{'name': o['name'], 'group': o['group'], 'kind': o['kind']} for o in self.options.values()],
                'fields': {name: {'min': lo, 'max': hi} for name, (lo, hi) in FIELDS.items()}}

    # ── wrestler values ─────────────────────────────────────────────────────
    @staticmethod
    def _check_field(slot, field, value=None):
        if not isinstance(slot, int) or isinstance(slot, bool) or not 0 <= slot < MAX_SLOTS:
            raise ValueError('Unknown wrestler slot.')
        if field not in FIELDS:
            raise ValueError('Unknown value.')
        if value is None:
            return None
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise ValueError('Enter a number.')
        lo, hi = FIELDS[field]
        if not lo <= value <= hi:
            raise ValueError('%s must be between %g and %g.' % (field, lo, hi))
        return float(value)

    def set_value(self, slot, field, value):
        value = self._check_field(slot, field, value)
        with self.lock:
            if self._open() is None:
                raise ValueError('WWE 2K26 is not running (or is a different build).')
            if not self._write_field(slot, field, value):
                raise ValueError('That wrestler is not in a match right now.')
            if (slot, field) in self.locks:
                self.locks[(slot, field)] = value
            return {'slot': slot, 'field': field, 'value': value}

    def set_lock(self, slot, fields, on):
        if not isinstance(fields, list) or not fields:
            raise ValueError('Choose a value to lock.')
        with self.lock:
            for field in fields:
                self._check_field(slot, field)
            if not on:
                for field in fields:
                    self.locks.pop((slot, field), None)
            else:
                if self._open() is None:
                    raise ValueError('WWE 2K26 is not running (or is a different build).')
                for field in fields:
                    address = self._field_address(slot, field)
                    current = self.proc.value(address, '<f') if address else None
                    if current is None or not math.isfinite(current):
                        raise ValueError('That wrestler is not in a match right now.')
                    lo, hi = FIELDS[field]
                    self.locks[(slot, field)] = min(max(current, lo), hi)
                self._start_thread()
            return {'locks': ['%d:%s' % key for key in sorted(self.locks)]}

    def clear_locks(self):
        with self.lock:
            self.locks.clear()
            return {'locks': []}

    def _start_thread(self):
        if self.thread is None or not self.thread.is_alive():
            self.stop.clear()
            self.thread = threading.Thread(target=self._hold, name='forge-script-extender', daemon=True)
            self.thread.start()

    def _hold(self):
        """Re-write every locked value until there are none left."""
        while not self.stop.wait(LOCK_INTERVAL):
            with self.lock:
                if not self.locks:
                    self.thread = None
                    return
                try:
                    if self._open() is None:
                        continue
                    for (slot, field), value in list(self.locks.items()):
                        self._write_field(slot, field, value)
                except (ValueError, OSError):
                    pass

    # ── options ─────────────────────────────────────────────────────────────
    def option_values(self):
        with self.lock:
            if self._open() is None:
                raise ValueError('WWE 2K26 is not running (or is a different build).')
            obj = self._settings()
            if not obj:
                raise ValueError('The game has not loaded its options yet. Go to the main menu first.')
            return {'values': {name: self.proc.value(obj + o['offset'], KINDS[o['kind']][0])
                               for name, o in self.options.items()}}

    def set_option(self, name, value):
        option = self.options.get(name)
        if option is None:
            raise ValueError('Unknown option.')
        fmt, lo, hi = KINDS[option['kind']]
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value != int(value) or not lo <= value <= hi:
            raise ValueError('%s takes a whole number from %d to %d.' % (name, lo, hi))
        with self.lock:
            if self._open() is None:
                raise ValueError('WWE 2K26 is not running (or is a different build).')
            obj = self._settings()
            if not obj or not self.proc.write(obj + option['offset'], struct.pack(fmt, int(value))):
                raise ValueError('The game has not loaded its options yet. Go to the main menu first.')
            return {'name': name, 'value': int(value)}

    # ── director actions ────────────────────────────────────────────────────
    def blocked(self):
        try:
            lines = (self.scripts / 'blocked_actions.txt').read_text(encoding='utf-8').splitlines()
        except OSError:
            return set()
        known = {a['name'] for a in self.actions}
        return {line.strip() for line in lines if line.strip() in known}

    def set_action(self, name, blocked):
        if name not in {a['name'] for a in self.actions}:
            raise ValueError('Unknown director action.')
        with self.lock:
            names = self.blocked()
            (names.add if blocked else names.discard)(name)
            text = ('-- Director actions switched off in Freedom Forge, one name per line.\n'
                    '-- The extender plugin re-reads this about once a second.\n' + ''.join(n + '\n' for n in sorted(names)))
            (self.scripts / 'blocked_actions.txt').write_text(text, encoding='utf-8')
            return {'blocked': sorted(names)}

    # ── Lua scripts: on/off switches ────────────────────────────────────────
    # Scripts/disabled_scripts.txt lists the scripts that are switched off, one file
    # name per line. The plugin reads it when the game starts and about once a second
    # after that, so a switch applies while the game runs.
    def _script_names(self):
        return sorted(p.name for p in self.scripts.glob('*.lua')) if self.scripts.is_dir() else []

    def disabled_scripts(self):
        try:
            lines = (self.scripts / DISABLED_SCRIPTS).read_text(encoding='utf-8').splitlines()
        except OSError:
            return set()
        return {line.strip().lower() for line in lines if line.strip() and not line.lstrip().startswith(('--', '#'))}

    def _describe(self, path):
        """First paragraph of the comment at the top of a script, for the switch list."""
        try:
            stamp = path.stat().st_mtime_ns
            cached = self._descriptions.get(path.name)
            if cached and cached[0] == stamp:
                return cached[1]
            with open(path, encoding='utf-8', errors='replace') as f:
                head = [next(f, '') for _ in range(40)]
        except OSError:
            return ''
        words = []
        for line in head:
            line = line.strip()
            if not line.startswith('--'):
                break
            line = line[2:].strip()
            if line.lower().startswith(path.name.lower()):       # "name.lua" or "name.lua: what it does"
                line = line[len(path.name):].lstrip(':').strip()
                if not line:
                    continue
            if not line:
                if words:
                    break
                continue
            words.append(line)
            if line.endswith(':'):                                # a list follows: stop at the lead-in
                words[-1] = line[:-1] + '.'
                break
        text = ' '.join(' '.join(words).split())
        end = text.find('. ')
        if end > 0:
            text = text[:end + 1]                                 # first sentence only
        text = text[:1].upper() + text[1:]
        self._descriptions[path.name] = (stamp, text)
        return text

    def _uses_hooks(self, path):
        """Whether a script's code asks for a hook (hook or on_call outside comments)."""
        try:
            stamp = path.stat().st_mtime_ns
            cached = self._hook_users.get(path.name)
            if cached and cached[0] == stamp:
                return cached[1]
            code = '\n'.join(line.split('--', 1)[0] for line in path.read_text(encoding='utf-8', errors='replace').splitlines())
        except OSError:
            return False
        found = bool(re.search(r'[.:](?:hook|on_call)\s*\(', code))
        self._hook_users[path.name] = (stamp, found)
        return found

    def _live_hooks(self, pid):
        """Hooks the extender in game process `pid` reports, by script file name (lower case)."""
        try:
            data = json.loads((self.scripts / HOOKS_STATUS).read_text(encoding='utf-8'))
            if not pid or data.get('pid') != pid:
                return None
            by_script = {}
            for row in data.get('hooks', []):
                by_script.setdefault(str(row['script']).lower(), []).append(
                    {'name': str(row['name']), 'kind': str(row['kind']), 'state': str(row['state'])})
            return by_script
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return None

    def script_list(self, live=None):
        """`live`: what _live_hooks gave for the running game, or None when it says nothing."""
        off = self.disabled_scripts()
        return [{'name': name, 'title': name[:-4].replace('_', ' ').capitalize(),
                 'description': self._describe(self.scripts / name), 'enabled': name.lower() not in off,
                 'uses_hooks': self._uses_hooks(self.scripts / name),
                 'hooks': None if live is None else live.get(name.lower(), [])}
                for name in self._script_names()]

    def set_script(self, name, enabled):
        with self.lock:
            names = self._script_names()
            if name not in names:
                raise ValueError('Unknown script.')
            off = {n for n in names if n.lower() in self.disabled_scripts()}
            (off.discard if enabled else off.add)(name)
            text = ('-- Scripts that are switched off, one file name per line.\n'
                    "-- Freedom Forge's Live systems page keeps this file; the extender re-reads it\n"
                    '-- about once a second, so a switch applies while the game runs.\n' + ''.join(n + '\n' for n in sorted(off)))
            try:
                (self.scripts / DISABLED_SCRIPTS).write_text(text, encoding='utf-8')
            except OSError as exc:
                raise ValueError('Could not save the script switches: %s' % exc) from exc
            return {'scripts': self.script_list()}

    # ── the plugin in the game folder ───────────────────────────────────────
    @staticmethod
    def _game_root(game_path):
        root = Path(game_path) if game_path else None
        return root if root is not None and (root / 'WWE2K26_x64.exe').is_file() else None

    @staticmethod
    def _digest(path):
        h = hashlib.sha256()
        with open(path, 'rb') as f:
            for block in iter(lambda: f.read(1 << 20), b''):
                h.update(block)
        return h.hexdigest()

    def _install_state(self, game_path):
        root = self._game_root(game_path)
        state = {'game_connected': root is not None, 'loader_present': False, 'installed': False, 'up_to_date': False}
        if root is None:
            return state
        plugins = next((p for p in (root / 'Plugins', root / 'plugins') if p.is_dir()), root / 'Plugins')
        state['loader_present'] = (root / 'dinput8.dll').is_file() and plugins.is_dir()
        target = plugins / PLUGIN
        if target.is_file():
            state['installed'] = True
            try:
                state['up_to_date'] = self._digest(target) == self.dll_sha256
            except OSError:
                pass
        return state

    def install(self, game_path, remove=False):
        """Copy the plugin into the game's Plugins folder (or take it out). The game must be closed:
        it keeps the file locked while running."""
        if self.error:
            raise ValueError(self.error)
        root = self._game_root(game_path)
        if root is None:
            raise ValueError('Connect the WWE 2K26 folder containing WWE2K26_x64.exe first.')
        with self.lock:
            if self.proc is None:
                self.proc = _Process()
            if self.proc.find_pid():
                raise ValueError('Close WWE 2K26 before installing or removing the script extender.')
            plugins = next((p for p in (root / 'Plugins', root / 'plugins') if p.is_dir()), None)
            target_names = (PLUGIN, 'wwe26_extender.path')
            if remove:
                removed = []
                if plugins is not None:
                    for name in target_names:
                        if (plugins / name).is_file():
                            (plugins / name).unlink()
                            removed.append(name)
                return dict(self._install_state(game_path), removed=removed)
            if plugins is None or not (root / 'dinput8.dll').is_file():
                raise ValueError('Install the Freedom Forge game loader first: the extender is started by it.')
            source = self.folder / 'wwe26_extender.dll'
            if self._digest(source) != self.dll_sha256:
                raise ValueError('Bundled script extender content changed: wwe26_extender.dll')
            raw = source.read_bytes()
            from engine.mod_loader import validate_dll
            validate_dll(raw)
            try:
                shutil.copyfile(source, plugins / PLUGIN)
                (plugins / 'wwe26_extender.path').write_text(str(self.scripts), encoding='utf-8')
            except PermissionError as exc:
                raise ValueError('Windows would not let Forge write to the game folder: %s' % exc) from exc
            return dict(self._install_state(game_path), installed_files=['Plugins/' + n for n in target_names])

    def close(self):
        self.stop.set()
        with self.lock:
            self.locks.clear()
            if self.proc is not None:
                self.proc.close()
