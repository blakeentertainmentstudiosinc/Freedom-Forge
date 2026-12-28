"""Launch external Windows tools without showing intimidating console windows.

The desktop entry already runs without a console; subprocesses must make the
same choice explicitly, since GUI parents do not suppress child console hosts.
"""
import os
import subprocess


def hidden_process_kwargs():
    """Return platform-compatible subprocess options, without a shell."""
    if os.name != 'nt':
        return {}
    options = {'creationflags': getattr(subprocess, 'CREATE_NO_WINDOW', 0x08000000)}
    startup = subprocess.STARTUPINFO()
    startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startup.wShowWindow = getattr(subprocess, 'SW_HIDE', 0)
    options['startupinfo'] = startup
    return options
