"""Projection of the bundled 2.4 extra-story catalog into command 232.

Historical availability windows have expired. The offline archival session
exposes the bundled entries; stage progress remains the account's own.
"""
import json
from pathlib import Path
from modules24.presets_gm import _available
from proto24 import iter_fields, varint

MODULE_NAME = 'chronology24'
HANDLED_CMDS = (231, 233)
ARCHIVE_BEGIN = 1
ARCHIVE_END = 4102444800  # 2100-01-01 UTC


def _u(tag, value): return varint(tag << 3) + varint(value)
def _msg(tag, value): return varint(tag << 3 | 2) + varint(len(value)) + value
def _act(identity): return _u(1, identity) + _u(2, ARCHIVE_BEGIN) + _u(3, ARCHIVE_END)


def load_catalog(path):
    raw = json.loads(Path(path).read_text(encoding='utf-8'))
    def index(name, key):
        result = {}
        for row in raw[name]:
            if not _available(row): continue
            identity = int(row[key])
            if identity <= 0 or identity in result: raise ValueError('invalid chronology ID: ' + name)
            result[identity] = row
        return result
    chapters = index('extrastorychapter', 'chapterId')
    areas = index('extrastoryarea', 'areaId')
    acts = index('extrastoryact', 'actId')
    lines = index('extrastoryline', 'storyLineId')
    if not chapters or not areas or not acts or not lines: raise ValueError('empty chronology catalog')
    return {'chapters': chapters, 'areas': areas, 'acts': acts, 'lines': lines}


def snapshot(state, raw, ctx):
    if list(iter_fields(raw)): raise ValueError('unexpected chronology request')
    cat = ctx['chronology_catalog']
    # SEA writers: chapter 0x6a43b4, area 0x7cdb60, act 0x6a21b0;
    # response 0x6a390c.
    body = _u(1, 0)
    for cid, chapter in sorted(cat['chapters'].items()):
        packed_areas = b''
        for aid, area in sorted(cat['areas'].items()):
            if int(area['chapterId']) != cid: continue
            packed_acts = b''.join(_msg(2, _act(actid)) for actid, act in sorted(cat['acts'].items())
                                   if int(act['areaId']) == aid)
            packed_areas += _msg(3, _u(1, aid) + packed_acts + _u(3, ARCHIVE_BEGIN) + _u(4, ARCHIVE_END))
        entry = (_u(1, cid) + _u(2, int(chapter['minPlayerLevel'])) + packed_areas +
                 _u(4, ARCHIVE_BEGIN) + _u(5, ARCHIVE_END) + _u(6, int(chapter['isNeedKey'])))
        body += _msg(2, entry)
    # Historical timed-event acquisition is closed. Grant the existing chapter
    # keys to local accounts at each original captain-level prerequisite.
    captain_level = state['main']['level']
    body += b''.join(_u(4, cid) for cid, row in sorted(cat['chapters'].items())
                     if int(row['isNeedKey']) and captain_level >= int(row['minPlayerLevel']))
    story = state.get('extra_progress',{})
    body += _u(3,int(story.get('dynamic',False))) + _u(6,int(story.get('enhance',False)))
    body += b''.join(_u(5,i) for i in story.get('lines',[]))
    body += b''.join(_u(7,i) for i in story.get('enhanced_acts',[]))
    return [(232, body)]


def activity(state, raw, ctx):
    fields = list(iter_fields(raw))
    if len(fields) != 1 or fields[0][0:2] != (1, 0):
        raise ValueError('invalid extra-story chapter selector')
    chapter = fields[0][2]
    cat = ctx['chronology_catalog']
    if chapter not in cat['chapters']:
        return [(234, _u(1, 1))]
    areas = {aid for aid, row in cat['areas'].items() if int(row['chapterId']) == chapter}
    # The native ActType enum labels 4 EXTRA_STORY_ACT_ACTIVITY. The response
    # uses the same repeated ExtraStoryAct type as ExtraStoryArea.act_list.
    body = _u(1, 0) + b''.join(_msg(2, _act(aid)) for aid, row in sorted(cat['acts'].items())
                                 if int(row['areaId']) in areas and int(row['actType']) == 4)
    return [(234, body)]


def register(registry, helpers):
    registry[231] = snapshot
    registry[233] = activity
