# -*- coding: utf-8 -*-
"""把新端值的类型强制转成旧 schema 期望的类型。"""
def coerce(kind, sub, v):
    if kind == 'skip':
        return None
    if kind == 'scalar':
        guard = 0
        while isinstance(v, (list, tuple)) and guard < 8:
            v = v[0] if v else 0
            guard += 1
        if isinstance(v, str):
            try: v = float(v) if sub in ('float','double') else int(v)
            except Exception: v = 0
        if v is None: v = 0
        return v
    if kind == 'poolstr':
        guard = 0
        while isinstance(v, (list, tuple)) and guard < 8:
            v = v[0] if v else None
            guard += 1
        return v if isinstance(v, str) else None
    if kind in ('arr','arr2','pstrarr','pstrarr2'):
        if v is None: return []
        if not isinstance(v, (list, tuple)): return []
        if kind in ('arr','pstrarr'):
            flat = []
            for x in v:
                if isinstance(x, (list, tuple)):
                    flat.extend(x)
                else:
                    flat.append(x)
            return flat
        out = []
        for x in v:
            if isinstance(x, (list, tuple)): out.append(list(x))
            else: out.append([x])
        return out
    return v
