# -*- coding: utf-8 -*-
import frida
dev = frida.get_local_device()
for p in dev.enumerate_processes():
    if 'atch' in p.name or 'Real' in p.name:
        print(p.pid, repr(p.name))
