"""Bounded session RAM for recently opened motion containers; no disk copies."""
from collections import OrderedDict
import threading

class MotionPayloadCache:
    def __init__(self,limit=64*1024*1024,max_entries=4):
        self.limit=limit;self.max_entries=max_entries;self.items=OrderedDict();self.bytes=0;self.lock=threading.RLock()
    def clear(self):
        with self.lock:self.items.clear();self.bytes=0
    def read(self,key,loader):
        # Single flight: paired preview requests share one decompression.
        with self.lock:
            if key in self.items:
                result=self.items.pop(key);self.items[key]=result;return result
            result=loader();size=len(result[0])
            if size<=self.limit:
                while self.items and (self.bytes+size>self.limit or len(self.items)>=self.max_entries):
                    _,prior=self.items.popitem(last=False);self.bytes-=len(prior[0])
                self.items[key]=result;self.bytes+=size
            return result
