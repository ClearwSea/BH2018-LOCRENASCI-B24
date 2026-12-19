"""Native guide reward claims, committed by AccountState.dispatch_module."""
from proto24 import decode, encode

MODULE_NAME = 'guide24'
HANDLED_CMDS = (185,)


def client_finished_guides(state):
    """Recover an interrupted first stigmata lesson without deleting receipts."""
    seen = set(state['guide_id_list'])
    # Step 10131 reports 1013 on start, before the player touches Avatar.
    # Only resume while the original upper-slot reward is still available.
    if 1013 in seen and not seen.intersection((1014, 1020, 1021, 1022, 1023)):
        missions = {m['mission_id']: m.get('status') for m in state['mission_list']}
        owner = next((a for a in state['avatar_list'] if a['avatar_id'] == 101), None)
        equipped = {a.get('stigmata_unique_id_1') for a in state['avatar_list']}
        if (missions.get(10001) == 5 and missions.get(10002) == 2
                and owner and not owner.get('stigmata_unique_id_1')
                and not any(r['id'] == 10102 and (r.get('is_done') or r.get('enter_times'))
                            for r in state['stage_list'])
                and any(s['id'] == 30004 and s['unique_id'] not in equipped
                        for s in state['stigmata_list'])):
            seen.remove(1013)
    return sorted(seen)


def claim(state, payload, ctx):
    identity = decode('GetGuideRewardReq', payload).get('guide_id', 0)
    config = ctx.get('native_guides', {}).get(identity)
    claimed = state.get('guide_reward_claimed', [])
    if not config or not config[0]:
        return [(186, encode('GetGuideRewardRsp', {'retcode':1}))]
    # Step type 3 sends 185 either before FinishOnEnd (9103) or after
    # FinishOnStart (9562). Both orders settle the same entitlement once.
    rewards, sync = [], []
    if identity not in claimed:
        reward, sync = ctx['grant_reward'](state, ctx['resolve_reward'](config[0]))
        state.setdefault('guide_reward_claimed', []).append(identity)
        rewards.append(reward)
    if identity not in state['guide_id_list']:
        state['guide_id_list'] = sorted([*state['guide_id_list'], identity])
    return sync + [(186, encode('GetGuideRewardRsp', {'retcode':0, 'reward_list':rewards}))]


def register(registry, helpers):
    registry[185] = claim
