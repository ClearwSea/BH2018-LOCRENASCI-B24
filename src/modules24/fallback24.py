"""Initialization queries and compatibility registration for the dormitory."""
from modules24 import dormitory24

MODULE_NAME = "fallback24"
_NAMES = {766: "GetWorldBossData",
          820: "SealedModeGetPlayerStatus"}
HANDLED_CMDS = tuple(_NAMES) + (602, 737, 1111) + dormitory24.HANDLED_CMDS


def register(registry, helpers):
    from bridge_schema24 import BRIDGE_COMMANDS
    import server24
    encode, decode = helpers["encode"], helpers["decode"]
    dormitory24.register(registry, helpers)
    # Local offline account has no social visitors or outstanding likes drops.
    registry[737] = lambda state, req, ctx: [(738, b'\x08\x00\x10\x00\x20\x00')]
    registry[1111] = lambda state, req, ctx: [(1112, b'\x08\x00\x10\x00\x18\x00')]
    def unavailable_challenge(state, req_bytes, ctx):
        from proto24 import iter_fields, varint
        chapter = 0
        for tag, wire, value in iter_fields(req_bytes):
            if tag == 1:
                if wire != 0 or value > 0xffffffff:
                    raise ValueError('invalid chapter selector')
                chapter = value
        # SEA writer 0xb133b8: retcode tag 1, chapter_id tag 5.
        # The local challenge mode is unavailable, not a successful empty mode.
        return [(603, b'\x08\x01\x28' + varint(chapter))]
    registry[602] = unavailable_challenge
    for cmd, name in _NAMES.items():
        def handler(state, req_bytes, ctx, name=name):
            request = decode(name + "Req", req_bytes)
            result = server24.response(name, request)
            return [(BRIDGE_COMMANDS[name][1], encode(name + "Rsp", result))]
        registry[cmd] = handler
