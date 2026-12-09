"""DLC configuration from the installed native tables, not stale JSON exports."""
from datetime import datetime
from functools import lru_cache
from pathlib import Path
import os
import re
import json

import muf_table

ROOT=Path(__file__).resolve().parents[2]


@lru_cache(maxsize=1)
def classes():
    result=dict(muf_table.load_classes(str(ROOT/'WOR_Offline/il2cpp/out/dump.cs')))
    # Server-only tables have no generated client class. Their complete row
    # layouts are checked against the native index and string pool by the reader.
    result['DLC304GetRewardNoUI']=[('int','m_ID'),('string','m_Reward')]
    result['DLC201StoryGroup']=[('int','m_StoryGroupID'),('int','m_StoryID'),
                                ('int','m_Probability'),('int','m_ProStory')]
    result['DLCQuest']=[('int','passPeriod'),('int','questId'),('string','description')]
    return result


@lru_cache(maxsize=None)
def rows(name):
    table=muf_table.load_table(name,str(ROOT/'_docs/muf'),classes())
    if table['meta'].get('partial') or table['meta'].get('schema_unknown'):
        raise ValueError('Unverified DLC schema: '+name)
    return [dict(zip(table['hdr'],row)) for row in table['rows']]


@lru_cache(maxsize=None)
def index(name):
    fields=classes()[name]
    table=muf_table.load_table(name,str(ROOT/'_docs/muf'),classes())
    keys=[field for _,field in fields[:table['meta']['keycols']]]
    return {tuple(row[k] for k in keys):row for row in rows(name)}


def get(name,*keys):
    return index(name).get(tuple(keys))


@lru_cache(maxsize=1)
def extensions():
    path=Path(os.environ.get('WOR_DLC_EXTENSION_CONFIG',str(ROOT/'_docs/dlc-full-config/config.json')))
    if not path.is_file():return {}
    with path.open(encoding='utf-8') as stream:document=json.load(stream)
    if document.get('revision')!=1 or document.get('source_version')!='1.6.46.841.1':
        raise ValueError('Unsupported DLC compatibility configuration')
    return document['tables']


@lru_cache(maxsize=None)
def extension_index(name):
    table=extensions().get(name)
    if not table:return {}
    result={}
    for row in table['rows']:
        key=tuple(row[field] for field in table['keys'])
        if key in result:raise ValueError('Duplicate DLC extension key')
        result[key]=row
    return result


def extension(name,*keys):
    return extension_index(name).get(tuple(keys))


def option_costs(name,key,option,legacy):
    source=extension(name,key)
    if source:return pairs(source['m_Cost%d'%option])
    energy=legacy['m_EnergyCost%d'%option]
    return [(int(value('uiDLCEnergyItemID')),energy)] if energy else []


def value(key,default=None):
    row=get('DLCConfig',key)
    return row['m_Paramter'] if row else default


def pairs(text):
    result=[]
    for part in str(text or '').split(';'):
        if not part.strip():continue
        columns=part.split(',')
        if len(columns)!=2:raise ValueError('Invalid item quantity pair')
        iid,num=map(int,columns)
        if iid<=0 or num<=0:raise ValueError('Invalid item quantity')
        result.append((iid,num))
    return result


def in_server_range(text,zone):
    for segment in text.split(';'):
        if not segment:continue
        match=re.fullmatch(r'(\d+)(?:-(\d+))?',segment)
        if not match:raise ValueError('Invalid configured server range')
        first=int(match[1]);last=int(match[2] or first)
        if first<=zone<=last:return True
    return False


def season(now,zone=None):
    explicit=os.environ.get('WOR_DLC_SEASON')
    if explicit:
        row=get('DLCSeason',int(explicit))
        if not row:raise ValueError('Unknown configured DLC season')
        return row
    current=datetime.fromtimestamp(now)
    zone=int(os.environ.get('WOR_ZONE_ID','60059')) if zone is None else zone
    valid=[row for row in rows('DLCSeason') if
           datetime.fromisoformat(row['m_StartTime'])<=current<=datetime.fromisoformat(row['m_EndTime'])
           and in_server_range(row['m_SubServerRangeID'],zone)]
    if len(valid)!=1:raise ValueError('No unique active configured DLC season')
    return valid[0]


def slots():
    return [rarity for rarity,count in pairs(value('vCardDeckRarityLimit','')) for _ in range(count)]
