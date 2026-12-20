"""Loopback game transport for the local SEA account fixture."""
import json
import logging
import secrets
import socketserver
import struct
import threading
from pathlib import Path

import server24
from bridge_schema24 import BRIDGE_COMMANDS
from proto24 import COMMANDS, decode, encode
from modules24 import avatar_equip, battle_stage, bulletin24, economy_gacha, modes_social, fallback24, weekday_training, guide24, island24, recharge24
from modules24.router import Router, default_helpers
from modules24.business_clock24 import SCOIN_LIMIT

HEADER = struct.Struct("!IHHIIIIIHIHI")
MAGIC = 0x01234567
TAIL = bytes.fromhex("89abcdef")
LIMIT = 4 * 1024 * 1024
GAME_COMMANDS = {**COMMANDS, **BRIDGE_COMMANDS}
NAMES = {ids[0]: name for name, ids in GAME_COMMANDS.items() if name != "GetDispatch"}
METADATA_PATH = Path(__file__).resolve().parents[1] / "docs" / "metadata.json"
if not METADATA_PATH.is_file():
    METADATA_PATH = Path(__file__).with_name("docs") / "metadata.json"
_protocol = json.loads(METADATA_PATH.read_text(encoding="utf-8-sig"))["sea24"]["protocol"]
METADATA_NAMES = {entry["id"]: name for name, entry in _protocol.items()}
# Pair by name, never cmd+1. Some messages are one-way and e.g. 586 replies on 593.
FAILURE_RESPONSES = {
    entry['id']: _protocol[name[:-3] + 'Rsp']['id']
    for name, entry in _protocol.items()
    if name.endswith('Req') and
    _protocol.get(name[:-3] + 'Rsp', {}).get('fields', [])[:1] == ['_retcode']
}
del _protocol


def failure_packets(cmd, payload):
    """Keep selector-aware replies for views which require an echoed identity."""
    try:
        if cmd in (121, 123, 334, 336, 338):
            return modes_social.signin_error(cmd, payload)
        if cmd in (114, 203, 288):
            return economy_gacha.reward_error(cmd, payload)
    except Exception:
        logging.exception("Could not echo request fields for cmd_id=%d", cmd)
    response = FAILURE_RESPONSES.get(cmd)
    return [(response, b'\x08\x01')] if response else []


def table_entry(value):
    for _ in range(8):
        value = (value >> 1) ^ (0xEDB88323 if value & 1 else 0)
    return value


CRC_TABLE = tuple(map(table_entry, range(256)))


def signature(payload):
    value = 0xF0E1D2C3 ^ 0xFFFFFFFF
    for byte in payload:
        value = CRC_TABLE[(value ^ byte) & 255] ^ (value >> 8)
    return value ^ 0xFFFFFFFF


def frame(command, payload, version=0, uid=0):
    checksum = 0 if command == 1 and not payload else signature(payload)
    return HEADER.pack(MAGIC, 1, version, 0, uid, 0, 0, 0, command, len(payload), 0, checksum) + payload + TAIL


def read_frame(stream):
    header = stream.read(HEADER.size)
    if not header:
        return None
    if len(header) != HEADER.size:
        raise ValueError("partial header")
    magic, protocol, version, _, uid, _, _, _, cmd, length, sign_type, crc = HEADER.unpack(header)
    if magic != MAGIC or protocol != 1 or length > LIMIT:
        raise ValueError("invalid header")
    payload = stream.read(length)
    if len(payload) != length or stream.read(4) != TAIL:
        raise ValueError("invalid packet length or tail")
    heartbeat = cmd == 1 and not payload and crc == 0
    if sign_type or (not heartbeat and crc != signature(payload)):
        raise ValueError("unsupported signature")
    return cmd, version, uid, payload


class Handler(socketserver.StreamRequestHandler):
    def setup(self):
        super().setup()
        self.send_lock = threading.Lock()
        self.push_version = 0
        self.player_uid = 0
        self.last_scoin = None

    def send_packet(self, command, body, version, uid):
        with self.send_lock:
            if command == 5:
                self.last_scoin = None
            elif command == 11 and body:
                main = decode("GetMainDataRsp", body)
                if "scoin" in main:
                    balance = main["scoin"]
                    if balance == self.last_scoin == SCOIN_LIMIT:
                        # SEA checks scoinSpecified before OnScoinChange, even for is_all.
                        del main["scoin"]
                        body = encode("GetMainDataRsp", main)
                    self.last_scoin = balance
            self.wfile.write(frame(command, body, version, uid))
            if getattr(self, 'abi_token', None) and self.player_uid:
                import time
                if command in (11, 63):
                    self.abi_seen.add(command)
                    if len(self.abi_seen) == 2 and self.abi_ready is None:
                        self.abi_ready = time.monotonic()
                elif command == 1 and self.abi_ready and time.monotonic() - self.abi_ready >= 10:
                    try:
                        (self.abi_dir / 'abi.live').write_text(self.abi_token, 'ascii')
                    except OSError:
                        pass
                    self.abi_token = None
            return body

    def handle(self):
        from uuid import uuid4
        session_id = uuid4().hex
        accounts = self.server.accounts
        authenticated_uid = 0
        from pathlib import Path
        self.abi_token = None
        self.abi_seen = set()
        self.abi_ready = None
        path = getattr(accounts.state, 'path', None)
        if path and Path(path).name == 'account.json' and Path(path).parent.name == 'save':
            self.abi_dir = Path(path).parent.parent
            try:
                self.abi_token = (self.abi_dir / 'abi.pending').read_text('ascii')
            except (OSError, UnicodeError):
                pass
        try:
            while packet := read_frame(self.rfile):
                cmd, version, uid, payload = packet
                name = NAMES.get(cmd)
                if name is None and cmd not in self.server.router.registry and not (cmd == 1 and not payload):
                    logging.warning("OPEN unknown cmd_id=%d name=%s bytes=%d peer=%s uid=%d version=%d "
                                    "first64=%s action=keep_session_no_reply",
                                    cmd, METADATA_NAMES.get(cmd, "<unlisted>"), len(payload),
                                    self.client_address[1], uid, version, payload[:64].hex())
                    continue
                logging.info("TCP req cmd_id=%d bytes=%d peer=%s uid=%d version=%d body=%s",
                             cmd, len(payload), self.client_address[1], uid, version,
                             "[auth omitted]" if cmd in (4, 6) else payload.hex())
                if cmd == 1 and not payload:
                    self.send_packet(1, b"", version, 0)
                    if self.player_uid and self.player_uid == accounts.uid:
                        from modules24.abyss_war24 import heartbeat
                        try:
                            with accounts.state.lock:
                                pushes = heartbeat(accounts.state,self.server.module_context,session_id) if self.player_uid==accounts.uid else []
                            for command, data in pushes:
                                self.send_packet(command,data,version,self.player_uid)
                        except Exception:
                            logging.exception("Endless heartbeat failed")
                    logging.info("TCP rsp cmd_id=1 bytes=0 peer=%s uid=0 version=%d body=",
                                 self.client_address[1], version)
                    continue
                if cmd != 4 and authenticated_uid and authenticated_uid != accounts.uid:
                    # The running session belongs to a different selected save.
                    return
                authorized = self.player_uid != 0 and uid == self.player_uid
                # Preserve the existing empty query responses when the optional
                # donor provider is absent; mutations still require a provider.
                legacy_query = ((cmd == 62 and 'gacha_pools' not in self.server.module_context) or
                                (cmd == 201 and 'shop_goods' not in self.server.module_context))
                if cmd in self.server.router.registry and not legacy_query:
                    if not authorized:
                        logging.warning("OPEN unauthenticated module request cmd_id=%d", cmd)
                        continue
                    try:
                        with accounts.state.lock:
                            if accounts.uid != self.player_uid:
                                return
                            context = self.server.module_context
                            if cmd in (139, 141, 143, 145, 147, 149, 219, 1201):
                                context = dict(context, abyss_session=session_id)
                            packets = accounts.state.dispatch_module(self.server.router, cmd, payload, context)
                    except Exception:
                        logging.exception("Module transaction failed cmd_id=%d", cmd)
                        packets = failure_packets(cmd, payload)
                    for response, body in packets:
                        body = self.send_packet(response, body, version, self.player_uid)
                        logging.info("TCP module rsp cmd_id=%d bytes=%d", response, len(body))
                    continue
                if name == "GetAvatarTeamData" and authorized:
                    with accounts.state.lock:
                        if accounts.uid != self.player_uid:
                            return
                        try:
                            body = battle_stage._snapshot(accounts.state.data)
                        except Exception:
                            logging.exception("Team snapshot failed")
                            body = bytes((8, 1))
                    self.send_packet(48, body, version, self.player_uid)
                    continue
                try:
                    if cmd in (24, 60, 129):
                        diagnostic = {24: "GetAvatarData", 60: "GetStageDropDisplay", 129: "FinishGuideReport"}[cmd]
                        logging.info("TCP %s selectors=%s", diagnostic, decode(diagnostic + "Req", payload))
                    req = decode(name + "Req", payload)
                    context = self.server.module_context
                    guide_updates = []
                    with accounts.state.lock:
                        active_uid = accounts.uid
                        if name != "GetPlayerToken" and authenticated_uid and authenticated_uid != active_uid:
                            return
                        if name == "GetPlayerToken":
                            with self.server.sessions_lock:
                                self.server.sessions.discard(self)
                                self.player_uid = 0
                            # This loopback-only endpoint serves the save selected by the
                            # launcher. PlayerPrefs can still describe the preceding save.
                            cached_uid = req.get("account_uid", "")
                            valid = (0 < len(cached_uid) <= 10 and cached_uid.isascii() and cached_uid.isdecimal() and
                                     0 < int(cached_uid) <= 0xffffffff and bool(req.get("account_token")))
                            authenticated_uid = active_uid if valid else 0
                            result = ({"retcode": 0, "uid": active_uid, "token": secrets.token_urlsafe(24)}
                                      if valid else {"retcode": 1})
                        elif name == "SyncTime" or (name == "GeneralActivityGetSchedule" and
                                                     authenticated_uid and uid == authenticated_uid):
                            # Time is global. SEA may fetch its schedule before login.
                            result = server24.response(name, req, ctx=context)
                        else:
                            if name == "PlayerLogin":
                                authorized = authenticated_uid != 0 and uid == authenticated_uid
                            if name == 'FinishGuideReport' and authorized:
                                result = accounts.state.finish_guides(req, context, sync=guide_updates)
                            elif authorized:
                                result = server24.response(name, req, accounts.state, context)
                            else:
                                result = {"retcode": 1}
                    response = GAME_COMMANDS[name][1]
                    body = encode(name + "Rsp", result)
                except Exception:
                    if not authorized or cmd not in FAILURE_RESPONSES or name in ("GetPlayerToken", "PlayerLogin"):
                        raise
                    logging.exception("Game request failed cmd_id=%d", cmd)
                    for response, body in failure_packets(cmd, payload):
                        self.send_packet(response, body, version, self.player_uid)
                    continue
                # The next tutorial step reads the ticket/depot immediately.
                for number, update in guide_updates:
                    self.send_packet(number, update, version, authenticated_uid)
                body = self.send_packet(response, body, version, authenticated_uid)
                if name == 'PlayerLogin' and result['retcode'] == 0:
                    with accounts.state.lock, self.server.sessions_lock:
                        self.player_uid = authenticated_uid
                        self.push_version = version
                        self.server.sessions.add(self)
                logging.info("TCP rsp cmd_id=%d retcode=%d bytes=%d peer=%s uid=%d version=%d body=%s",
                             response, result["retcode"], len(body), self.client_address[1],
                             authenticated_uid, version, "[auth omitted]" if response == 5 else body.hex())
        except (ValueError, OSError) as exc:
            logging.warning("OPEN TCP %s", exc)
        finally:
            with accounts.state.lock, self.server.sessions_lock:
                departing = self in self.server.sessions
                self.server.sessions.discard(self)
                if (departing and 'battle_lab_mailbox' in self.server.module_context and
                        accounts.uid == self.player_uid and not any(
                            session.player_uid == self.player_uid for session in self.server.sessions)):
                    from modules24.battle_lab24 import clear_session
                    try:
                        clear_session(accounts.state, self.server.module_context)
                    except OSError:
                        logging.exception('OPEN training mailbox cleanup after disconnect')


class GameServer(socketserver.ThreadingTCPServer):
    # A force-stop can leave prior client sockets in TIME_WAIT. This allows
    # rebinding the listener while still rejecting a live competing listener.
    allow_reuse_address = True

    def push(self, packets):
        uid = self.accounts.uid
        with self.sessions_lock:
            sessions = tuple((session, session.push_version) for session in self.sessions if session.player_uid == uid)
        for session, version in sessions:
            try:
                for command, body in packets:
                    session.send_packet(command, body, version, uid)
            except OSError:
                logging.warning('OPEN GM push session disconnected')


def create_game(port, accounts, module_context=None):
    if (module_context or {}).get('stage_config'):
        battle_stage.recover_interrupted_stage(accounts.state)
        # Convert legacy sweep balances before either inventory or avatar snapshots.
        account = accounts.state
        with account.lock:
            if account.data.get('endless_runtime',{}).get('active') or any(row['id'] in island24.SWEEP_FRAGMENTS for row in account.data.get('material_list', ())):
                from copy import deepcopy
                candidate = deepcopy(account.data)
                island24.migrate_sweep_fragments(candidate, module_context)
                # A new process cannot resume the previous Unity battle.
                if candidate.get('endless_runtime',{}).get('active'):
                    candidate['endless_runtime']['active'] = None
                if candidate != account.data:
                    account._validate(candidate)
                    if account.path is not None:
                        account._save(candidate)
                    account.data = candidate
    server = GameServer(("127.0.0.1", port), Handler)
    server.daemon_threads = True
    server.accounts = accounts
    server.sessions = set()
    server.sessions_lock = threading.Lock()
    server.module_context = dict(module_context or {})
    modules = [avatar_equip, battle_stage, bulletin24, economy_gacha, modes_social, fallback24, guide24, island24, recharge24]
    if 'chronology_catalog' in server.module_context:
        from modules24 import chronology24
        modules.append(chronology24)
    if 'weekday_catalog' in server.module_context:
        modules.append(weekday_training)
    from modules24 import player_actions, progress24, abyss24, sakura24
    server.router = Router([*modules, player_actions, progress24, abyss24, sakura24], default_helpers())
    server.router.expected_responses = FAILURE_RESPONSES
    return server
