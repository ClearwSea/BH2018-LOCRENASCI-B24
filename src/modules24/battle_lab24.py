"""Isolated SEA training session and the app-private client control protocol."""
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import secrets
import tempfile
import time
import uuid

STAGE_ID = 10998
PENDING_SECONDS = 86400
CAPABILITIES = {'model', 'ai', 'reset', 'hp', 'life', 'shield', 'sp'}
DEFAULT_SETTINGS = dict(model='UlyssesFast', ai=False, hp=100, life='normal', shield='none')
SETTINGS_FILES = ('battle-lab', 'battle-ack', 'battle-ack.tmp', 'battle-sp', 'battle-sp-ack', 'battle-sp-ack.tmp')


def runtime_context(stage, files):
    manifest = stage / 'docs/battle-lab24.json'
    if not manifest.is_file():
        return {}
    data = json.loads(manifest.read_text(encoding='utf-8'))
    controls = data['capabilities']
    if data['stage_id'] != STAGE_ID or not isinstance(controls, list) or any(
            not isinstance(name, str) or name not in CAPABILITIES for name in controls):
        raise ValueError('invalid training client manifest')
    context = {'battle_lab_stage_id': STAGE_ID, 'battle_lab_capabilities': frozenset(controls)}
    if files is not None:
        directory = Path(files) / 'gm-mailbox'
        if not directory.is_absolute():
            raise ValueError('training mailbox path must be absolute')
        context['battle_lab_mailbox'] = directory
    return context


def _now(ctx):
    return int(ctx.get('battle_lab_clock', time.time)())


def _stage_id(ctx):
    identity = ctx.get('battle_lab_stage_id')
    if type(identity) is not int or not 0 < identity <= 0xffffffff or identity == 152021:
        raise ValueError('dedicated training stage is not configured')
    provider = ctx.get('stage_config')
    if not callable(provider) or provider(identity) is not None:
        raise ValueError('training stage collides with or cannot check normal stages')
    return identity


def stage_id(ctx):
    return _stage_id(ctx) if ctx.get('battle_lab_stage_id') is not None else None


def _active(runtime):
    active = runtime.get('active')
    return active if active and active.get('kind') == 'battle_lab24' else None


def _settings(runtime, ctx):
    capabilities = ctx.get('battle_lab_capabilities', ())
    saved = runtime.get('lab_settings', {})
    return {key: saved.get(key, value) if key in capabilities else value
            for key, value in DEFAULT_SETTINGS.items()}


def _ack(ctx, name, token, revision):
    directory = ctx.get('battle_lab_mailbox')
    if directory is None:
        return False
    try:
        with (directory / name).open('rb') as stream:
            return stream.read(80).strip() == f'{token} {revision}'.encode('ascii')
    except FileNotFoundError:
        return False


def _write(ctx, name, line):
    directory = ctx['battle_lab_mailbox']
    directory.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=directory, prefix=name + '.', delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(line.encode('ascii') + b'\n')
        os.replace(temporary, directory / name)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _clear(ctx, names):
    directory = ctx.get('battle_lab_mailbox')
    if directory is not None:
        for name in names:
            (directory / name).unlink(missing_ok=True)


def expire(state, ctx):
    runtime = state.get('stage_runtime', {})
    pending = runtime.get('lab_pending')
    if pending and _now(ctx) >= pending['expires']:
        del runtime['lab_pending']
        return True
    return False


def arm(state, ctx):
    identity = _stage_id(ctx)
    runtime = state.setdefault('stage_runtime', {})
    if runtime.get('active'):
        raise ValueError('battle already active / 请先退出当前战斗')
    runtime['lab_pending'] = {'stage_id': identity, 'expires': _now(ctx) + PENDING_SECONDS}
    return status(state, ctx)


def status(state, ctx):
    runtime = state.get('stage_runtime', {})
    expire(state, ctx)
    pending = runtime.get('lab_pending')
    active = _active(runtime)
    revision = active.get('revision', 0) if active else 0
    sp_revision = active.get('sp_revision', 0) if active else 0
    return {'status': 'active' if active else 'pending' if pending else 'idle',
            'active': bool(active), 'stage_id': stage_id(ctx), 'available': 'battle_lab_mailbox' in ctx,
            'expires': pending['expires'] if pending else None,
            'settings': _settings(runtime, ctx), 'capabilities': sorted(ctx.get('battle_lab_capabilities', ())),
            'settings_pending': bool(active and not _ack(ctx, 'battle-ack', active['token'], revision)),
            'sp_pending': bool(sp_revision and not _ack(ctx, 'battle-sp-ack', active['token'], sp_revision))}


def cancel(state):
    runtime = state.get('stage_runtime', {})
    changed = runtime.pop('lab_pending', None) is not None
    if _active(runtime):
        runtime['active'] = None
        changed = True
    return changed


def command(state, ctx, action, fields=None):
    """Calculate the account transition before publishing the client command."""
    if action == 'battle_open':
        return arm(state, ctx)
    if action in ('battle_state', 'battle_status'):
        return status(state, ctx)
    _stage_id(ctx)
    runtime = state.setdefault('stage_runtime', {})
    active = _active(runtime)
    capabilities = ctx.get('battle_lab_capabilities', ())
    if action == 'battle_set':
        fields = fields or {}
        updates = {key: fields[key] for key in DEFAULT_SETTINGS if key in fields}
        if not updates or not updates.keys() <= capabilities:
            raise ValueError('当前训练场不支持该设置')
        validators = {
            'model': lambda x: x in ('UlyssesFast', 'RobotAssistant', 'DeadWalker'),
            'ai': lambda x: type(x) is bool,
            'hp': lambda x: type(x) is int and x in (100, 200, 500, 1000, 2000, 5000, 10000, 20000, 50000, 100000),
            'life': lambda x: x in ('normal', 'true'),
            'shield': lambda x: x in ('none', 'normal'),
        }
        if any(not validators[key](value) for key, value in updates.items()):
            raise ValueError('无效的木桩设置')
        if active and ('reset' not in capabilities or status(state, ctx)['settings_pending']):
            raise ValueError('木桩尚未同步，请稍后再试')
        runtime['lab_settings'] = {**_settings(runtime, ctx), **updates}
        if active:
            active['revision'] += 1
    elif action in ('battle_reset', 'battle_fill_sp'):
        capability = 'reset' if action == 'battle_reset' else 'sp'
        if capability not in capabilities:
            raise ValueError('当前训练场不支持该操作')
        if not active:
            raise ValueError('请先进入训练场')
        current = status(state, ctx)
        field = 'revision' if action == 'battle_reset' else 'sp_revision'
        if current['settings_pending']:
            raise ValueError('木桩尚未同步，请稍后再试')
        if field == 'sp_revision' and current['sp_pending']:
            raise ValueError('正在补充全队 SP')
        active[field] = active.get(field, 0) + 1
    else:
        raise ValueError('不支持的训练场操作')
    return status(state, ctx)


def publish_settings(state, ctx):
    runtime = state.get('stage_runtime', {})
    active = _active(runtime)
    if active and 'battle_lab_mailbox' in ctx:
        settings = _settings(runtime, ctx)
        _write(ctx, 'battle-lab', f"{active['token']} {active['revision']} {settings['model']} "
               f"{int(settings['ai'])} {settings['hp']} {settings['life']} {settings['shield']}")


def clear_session(account, ctx, *, expired_only=False):
    if 'battle_lab_mailbox' not in ctx:
        return
    with account.lock:
        candidate = deepcopy(account.data)
        changed = expire(candidate, ctx) if expired_only else cancel(candidate)
        if changed:
            if account.path is not None:
                account._save(candidate)
            account.data = candidate
        if changed or not expired_only:
            _clear(ctx, ('battle-open', *SETTINGS_FILES))


def gm(mailbox, request):
    nonce, expires = request.get('nonce'), request.get('expires')
    if not isinstance(nonce, str) or str(uuid.UUID(nonce)) != nonce:
        raise ValueError('无效请求编号')
    if type(expires) is not int or expires < int(time.time() * 1000):
        raise ValueError('请求已过期')
    account, ctx = mailbox.account, mailbox.context
    action = request['action']
    if action not in ('battle_state', 'battle_status') and 'battle_lab_mailbox' not in ctx:
        raise ValueError('训练场资源读取失败')
    with account.lock:
        if nonce in account.data.get('gm_nonces', []):
            raise ValueError('请求已处理')
        clear_session(account, ctx, expired_only=True)
        candidate = deepcopy(account.data)
        command(candidate, ctx, action, request)
        if action not in ('battle_state', 'battle_status'):
            candidate.setdefault('gm_nonces', []).append(nonce)
            account._validate(candidate, account.data)
        # Publish before committing the nonce. If mailbox I/O fails, no
        # compensating save is needed even when the disk is also unavailable.
        try:
            active = _active(candidate.get('stage_runtime', {}))
            if action == 'battle_open':
                _clear(ctx, SETTINGS_FILES)
                _write(ctx, 'battle-open', str(_stage_id(ctx)))
            elif action in ('battle_set', 'battle_reset'):
                publish_settings(candidate, ctx)
            elif action == 'battle_fill_sp':
                _write(ctx, 'battle-sp', f"{active['token']} {active['sp_revision']}")
            if candidate != account.data:
                if account.path is not None:
                    account._save(candidate)
                account.data = candidate
        except OSError:
            if action == 'battle_open':
                _clear(ctx, ('battle-open',))
            elif action == 'battle_fill_sp':
                _clear(ctx, ('battle-sp',))
            elif action in ('battle_set', 'battle_reset'):
                publish_settings(account.data, ctx)
            raise
        return {'nonce': nonce, 'ok': True, 'battle': status(candidate, ctx)}


def begin(state, req_bytes, ctx):
    from modules24.battle_stage import _fields, _scalar, _repeated_uint, _uint, _message_field
    stage_id = _stage_id(ctx)
    fields = _fields(req_bytes)
    runtime = state.setdefault('stage_runtime', {})
    fingerprint = hashlib.sha256(req_bytes).hexdigest()
    active = runtime.get('active')
    if active:
        if active.get('kind') == 'battle_lab24' and active['fingerprint'] == fingerprint:
            return [(44, bytes.fromhex(active['begin_response']))]
        return [(44, _uint(1, 1))]
    if status(state, ctx)['status'] != 'pending' or runtime['lab_pending']['stage_id'] != stage_id:
        return [(44, _uint(1, 2))]
    if _scalar(fields, 3) or _scalar(fields, 4) or _repeated_uint(fields, 5):
        return [(44, _uint(1, 5))]
    slots = _repeated_uint(fields, 2)
    occupied = [value for value in slots if value]
    owned = {a['avatar_id'] for a in state.get('avatar_list', []) if a.get('star', 0)}
    if not 1 <= len(slots) <= 3 or not occupied or len(occupied) != len(set(occupied)) or not set(occupied) <= owned:
        return [(44, _uint(1, 5))]
    key = secrets.token_hex(16)
    response = _uint(1, 0) + _uint(2, stage_id) + _uint(3, 0) + _uint(5, 0) + _message_field(6, key.encode('ascii')) + _uint(7, 0)
    runtime['active'] = {'kind': 'battle_lab24', 'stage_id': stage_id, 'token': secrets.token_hex(16),
                         'revision': 1,
                         'fingerprint': fingerprint, 'sign_key': key,
                         'begin_response': response.hex()}
    runtime.pop('lab_pending', None)
    return [(44, response)]


def end(state, req_bytes, ctx):
    from modules24.battle_stage import _fields, _scalar, _repeated_uint, _uint
    fields = _fields(req_bytes)
    bodies = [v for n, w, v in fields if n == 1 and w == 2]
    signs = [v for n, w, v in fields if n == 2 and w == 2]
    if len(bodies) != 1 or len(signs) != 1:
        return [(46, _uint(1, 2))]
    body, sign = bodies[0], signs[0]
    digest = hashlib.sha256(body + b'\0' + sign).hexdigest()
    runtime = state.get('stage_runtime', {})
    for receipt in runtime.get('lab_settlements', []):
        if receipt['digest'] == digest:
            return [(46, bytes.fromhex(receipt['response']))]
    active = runtime.get('active')
    if not active or active.get('kind') != 'battle_lab24':
        return None
    from modules24.native_metadata import verify_stage_signature
    if not verify_stage_signature(body, sign, active['sign_key']):
        return [(46, _uint(1, 2))]
    values = _fields(body)
    if _scalar(values, 1) != active['stage_id'] or _scalar(values, 2) not in (1, 2, 3, 4):
        return [(46, _uint(1, 2))]
    if _scalar(values, 4) or _scalar(values, 5) or _repeated_uint(values, 6) or any(n == 7 for n, _, _ in values):
        return [(46, _uint(1, 3))]
    response = b''.join(_uint(tag, value) for tag, value in
                        ((1, 0), (2, active['stage_id']), (3, 0), (4, 0), (5, 0), (7, 0), (8, 0)))
    receipts = runtime.setdefault('lab_settlements', [])
    receipts.append({'digest': digest, 'response': response.hex()})
    del receipts[:-8]
    runtime['active'] = None
    return [(46, response)]


def sync_after_stage(account, ctx, cmd, packets, previous):
    if 'battle_lab_mailbox' not in ctx:
        return
    active = _active(account.data.get('stage_runtime', {}))
    if cmd == 43 and active and packets[0][1].startswith(b'\x08\x00'):
        _clear(ctx, ('battle-open',))
    elif cmd == 45 and _active(previous.get('stage_runtime', {})) and active is None:
        _clear(ctx, ('battle-open', *SETTINGS_FILES))
