"""Local B24 bracket simulation in native units of 1,000 degrees."""
from random import Random
from modules24 import business_clock24


def season(begin):
    day = business_clock24.business_date(begin)
    return (day.toordinal()-1)//7*2 + int(day.weekday() >= 3)


def forecast(row, temp, period, cooling):
    from modules24.modes_social import _endless_seed
    rng = Random(_endless_seed('climate24', period, row['groupLevel']))
    base = max(1, float(row['baseHardLevel']))
    low, high = int(row['minAdjustTime']), int(row['maxAdjustTime'])
    # Sample 500 captains over three late floors. A slower cohort needs
    # more attempts. These coefficients are local, not official drop data.
    target = (low+high)/2
    load = (.72 + .28*temp/base) * rng.uniform(.77,1.13)
    passed = []
    for _ in range(500):
        skill = rng.lognormvariate(0,.31)
        attempts = rng.randint(1,4)
        for floor in range(3):
            seconds = target*load*(.94+.06*floor)/skill
            best = seconds*min(rng.uniform(.83,1.32) for _ in range(attempts))
            if best <= high:
                passed.append(best)
    passed.sort()
    rate = len(passed)/1500
    ratio = passed[len(passed)//2]/target if passed else 2
    cooling = rate < .78 or (cooling and (rate < .86 or ratio > 1.03))
    step = max(1, round(float(row['deltaHardLevel'])*int(row['adjustPeriod'])/1000))
    if cooling or ratio > 1.05:
        delta = -step*(2 if cooling else 1)
    elif rate > .94 and ratio < .90:
        delta = step
    else:
        delta = 0
    return max(0,min(180,temp+delta)), cooling


def advance(state, current, groups):
    if 'climate' in current:
        return
    history = state.get('endless_history', [])
    previous = history[-1] if history else {}
    end = season(current['begin'])
    # Bound first login work after a long absence. Old saves start at
    # catalog temperature without regenerating opponents or backpay.
    start = max(end-8,season(previous['begin'])) if 'climate' in previous else end
    temps, cooling = {}, {}
    for gid, row in groups.items():
        key = str(gid)
        temp = previous.get('climate',{}).get(key,int(float(row.get('baseHardLevel',0))))
        cold = previous.get('cooling',{}).get(key,False)
        if row.get('adjustPeriod'):
            for period in range(start,end):
                temp,cold = forecast(row,temp,period,cold)
        temps[key],cooling[key] = temp,cold
    current.update(climate=temps,cooling=cooling)
