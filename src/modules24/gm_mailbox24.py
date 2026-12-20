"""Private-file GM mailbox, operating on the live account transaction lock."""
from copy import deepcopy
import json
import logging
import os
from pathlib import Path
import time
import uuid

from modules24 import economy_gacha, editor_api24
from modules24.presets_gm import read_json_catalog


class Mailbox:
    def __init__(self, directory, account, context, catalog_path, push):
        self.directory = Path(directory)
        self.account, self.context, self.push = account, context, push
        self.catalog = read_json_catalog(catalog_path)
        self.last = None

    def execute(self, command):
        handler = self.context.get('gm_command_handler')
        if handler is not None:
            result = handler(self, command, self._execute_original)
            if result is not None:
                return result
        return self._execute_original(command)

    def _execute_original(self, command):
        nonce = command.get('nonce')
        if not isinstance(nonce, str) or str(uuid.UUID(nonce)) != nonce:
            raise ValueError('无效请求编号')
        expires = command.get('expires')
        if type(expires) is not int or expires < int(time.time() * 1000):
            raise ValueError('请求已过期')
        action = command.get('action')
        account, ctx = self.account, self.context
        packets = []
        with account.lock:
            if nonce in account.data.get('gm_nonces', []):
                raise ValueError('请求已处理')
            if action == 'editor':
                result = editor_api24.apply(account, self.catalog, command.get('operation'), ctx['grant_reward'], nonce)
                packets = result['packets']
                data = None
            else:
                candidate = deepcopy(account.data)
                if action == 'shop_catalog':
                    data = economy_gacha.shop_catalog(candidate, ctx)
                elif action == 'supply_state':
                    data = economy_gacha.supply_catalog(candidate, ctx)
                elif action == 'supply_history':
                    data = economy_gacha.supply_history(candidate, command.get('page', 0))
                elif action == 'shop_switch':
                    data = economy_gacha.shop_switch_slot(candidate, ctx, command.get('shop_id'), command.get('slot'), command.get('goods_id'), command.get('expected'))
                    packets = economy_gacha.shop_list(candidate, b'', ctx)
                elif action == 'supply_switch':
                    data = economy_gacha.supply_switch(candidate, ctx, command.get('channel'), command.get('target'), command.get('expected'))
                    packets = economy_gacha.gacha_display(candidate, b'', ctx)
                else:
                    raise ValueError('不支持的 GM 操作')
                if action not in ('shop_catalog', 'supply_state', 'supply_history'):
                    candidate.setdefault('gm_nonces', []).append(nonce)
                    account._validate(candidate)
                    if account.path is not None:
                        account._save(candidate)
                    account.data = candidate
        if packets:
            self.push(packets)
        return {'nonce': nonce, 'ok': True, 'message': json.dumps(data, ensure_ascii=False) if data is not None else '已完成', 'result': data}

    def poll(self):
        path = self.directory / 'request.json'
        if not path.is_file():
            return
        raw = path.read_bytes()
        if raw == self.last:
            return
        self.last = raw
        command = {}
        try:
            if len(raw) > 8192:
                raise ValueError('请求过大')
            command = json.loads(raw)
            if not isinstance(command, dict):
                raise ValueError('无效请求')
            result = self.execute(command)
        except Exception as exc:
            logging.exception('OPEN GM request failed')
            result = {'nonce': command.get('nonce', ''), 'ok': False, 'message': str(exc)}
        self.directory.mkdir(parents=True, exist_ok=True)
        temporary = self.directory / 'reply.tmp'
        temporary.write_text(json.dumps(result, ensure_ascii=False), encoding='utf-8')
        os.replace(temporary, self.directory / 'reply.json')
