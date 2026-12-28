"""Keep independently opened data and database editors in their own windows."""
import re

class WindowStates:
    def __init__(self, shared):
        self.shared=shared
        self.sessions={}
    def for_window(self, key):
        if not key:
            return self.shared
        if not re.fullmatch(r'(?:mods|trace|live|preview|clips|files|data|imports|content|sources|review|(?:section|tool)-[a-z0-9_-]+)',key):
            raise ValueError('Invalid workshop window')
        return _WindowState(self.shared,self.sessions.setdefault(key,{'data':None,'database':None,'material':None}))

class _WindowState:
    def __init__(self, shared, local):self.shared,self.local=shared,local
    def __getitem__(self,key):return (self.local if key in ('data','database','material') else self.shared)[key]
    def __setitem__(self,key,value):(self.local if key in ('data','database','material') else self.shared)[key]=value
