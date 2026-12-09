"""Replay an exact completed mutation choice without spending or choosing again."""
import copy
import hashlib

_workshop = None


def begin_client_session():
    if _workshop is not None:
        with _workshop.transaction({}):
            # Full Role_Init is a new sequence namespace; socket reconnect is not.
            _workshop.G.doc().setdefault(_workshop.KEY, {}).pop('effect_confirmation_requests', None)


def install(workshop):
    global _workshop
    _workshop = workshop
    original_choose = workshop._choose
    original_preview = workshop._preview
    G, P, KEY = workshop.G, workshop.P, workshop.KEY

    def preview(kind, equip, candidate, **extra):
        original_preview(kind, equip, candidate, **extra)
        G.doc()[KEY].pop('effect_confirmation', None)

    def choose(ctx, kind, op):
        if kind != 'effect':
            return original_choose(ctx, kind, op)

        def action():
            box = G.doc().setdefault(KEY, {})
            pending = workshop.pending()
            accept = bool(workshop._arg(ctx))
            seq = int(ctx.get('seq') or 0)
            request = hashlib.sha256(bytes(ctx.get('cs') or b'')).hexdigest()
            previous = box.get('effect_confirmation') or {}
            history = box.get('effect_confirmation_requests') or []
            highest = max((int(r[0]) for r in history), default=0)
            if pending:
                if pending.get('kind') != kind:
                    raise ValueError('no matching workshop preview')
                # A late retry for a completed choice must never choose a newer roll.
                if seq > 0 and seq <= highest:
                    raise ValueError('older confirmation retry; refresh equipment list')
                uid = pending['uid']
                equip = workshop._equip(uid)
                if accept:
                    if workshop._signature(equip) != pending['before']:
                        raise ValueError('equipment changed after preview; discard this result')
                    workshop._commit(ctx, equip, pending['equip'])
                body = workshop._scalar(op, uiEquipUid=uid, bTheNewOne=int(accept))
                box['effect_confirmation'] = dict(version=1, kind=kind, uid=uid,
                    accept=accept, after=workshop._signature(equip), body=body.hex())
                if seq > 0:
                    box['effect_confirmation_requests'] = (history + [[seq, request]])[-32:]
                box.pop('pending', None)
                return body
            if previous.get('kind') != kind or previous.get('accept') != accept:
                raise ValueError('no matching workshop preview')
            equip = workshop._equip(int(previous['uid']))
            if workshop._signature(equip) != previous['after']:
                raise ValueError('completed equipment changed; refresh equipment list')
            # Send authoritative state again, even if its earlier prepush was lost.
            workshop._handlers()._push(ctx, update=[copy.deepcopy(equip)])
            workshop._handlers()._hero_push_for_equips(ctx, [equip])
            ctx['equipment_confirmation_replayed'] = True
            if seq > 0:
                history = history + [[seq, request]]
                history.sort(key=lambda row: int(row[0]))
                box['effect_confirmation_requests'] = history[-32:]
            return bytes.fromhex(previous['body'])

        return workshop._run(ctx, op, action)

    workshop._preview = preview
    workshop._choose = choose
