"""DLC initialization encoding with native float camera coordinates."""
import proto2
import struct
import json
from functools import lru_cache
from pathlib import Path
from sdp import w_sbeg,w_send,w_map,w_pos,w_header,w_varint,r_varint,Field


def float_field(tag,value):
    # Native SDP compresses IEEE bits as a varint, not four raw bytes.
    bits=struct.unpack('<I',struct.pack('<f',value))[0]
    return w_header(tag,2)+w_varint(bits)


def parse_fields(raw):
    def one(offset,depth):
        if depth>24 or offset>=len(raw):raise ValueError('Truncated or deeply nested DLC request')
        header=raw[offset];offset+=1
        typ,tag=header>>4,header&15
        if tag==15:tag,offset=r_varint(raw,offset)
        if typ in (0,1,2,3):
            value,offset=r_varint(raw,offset)
            if typ==1:value=-value
            if typ==2 and value>=2**32:raise ValueError('Native float exceeds 32 bits')
        elif typ==4:
            size,offset=r_varint(raw,offset)
            if size>len(raw)-offset:raise ValueError('Truncated DLC string')
            value=raw[offset:offset+size];offset+=size
        elif typ in (5,6):
            count,offset=r_varint(raw,offset)
            if count>100000:raise ValueError('Oversized DLC container')
            values=[]
            for _ in range(count*(2 if typ==6 else 1)):
                field,offset=one(offset,depth+1);values.append(field)
            value=count,values
        elif typ==7:
            value=[]
            while offset<len(raw) and raw[offset]>>4!=8:
                field,offset=one(offset,depth+1);value.append(field)
            if offset>=len(raw):raise ValueError('DLC structure has no terminator')
            end=raw[offset];offset+=1
            if end&15==15:_,offset=r_varint(raw,offset)
        else:raise ValueError('Invalid DLC field type')
        return Field(tag,typ,value),offset
    root,end=one(0,0)
    if root.typ!=7 or end!=len(raw):raise ValueError('Invalid DLC request envelope')
    return root.value,end


def map_bytes(data):
    values=dict(data)
    position=values.pop('stPosition',None)
    body=proto2._enc_fields(proto2.ST()['CmdDLCMap'],values,0)
    if position:
        body+=w_sbeg(4)
        for tag,name in enumerate(('fPosX','fPosY','fPosZ')):
            body+=float_field(tag,float(position.get(name,0)))
        body+=w_pos(3,int(position.get('uiLastOperateChess',0)))+w_send()
    return w_sbeg(0)+body+w_send()


def initialization(fields):
    return encode(30902,{'stDLC':fields})


@lru_cache(maxsize=1)
def schemas():
    with Path(__file__).with_name('dlc_protocol.json').open(encoding='ascii') as stream:
        document=json.load(stream)
    if document.get('source_version')!='1.6.46.841.1':
        raise ValueError('Unverified DLC protocol revision')
    return document


def _fields(name):
    result=schemas()['struct'].get(name,proto2.ST().get(name))
    if result is None:raise ValueError('Unknown DLC protocol structure: '+name)
    return result


def _value(tag,tc,value,depth):
    if depth>24:raise ValueError('DLC protocol nesting limit exceeded')
    if tc.startswith('vec:'):
        return w_header(tag,5)+w_varint(len(value))+b''.join(
            _value(0,tc[4:],item,depth+1) for item in value)
    if tc.startswith('map:'):
        key_type,element_type=tc[4:].split(',',1)
        return w_header(tag,6)+w_varint(len(value))+b''.join(
            _value(0,key_type,key,depth+1)+_value(0,element_type,item,depth+1)
            for key,item in value.items())
    if tc in ('11','12'):
        bits=struct.unpack('<I' if tc=='11' else '<Q',struct.pack('<f' if tc=='11' else '<d',value))[0]
        return w_header(tag,2 if tc=='11' else 3)+w_varint(bits)
    if tc=='13':
        from sdp import w_str
        return w_str(tag,value)
    if tc.isdigit():return proto2._enc_num(tag,value)
    return w_sbeg(tag)+_body(_fields(tc.removeprefix('T:')),value,depth+1)+w_send()


def _body(fields,values,depth):
    if not isinstance(values,dict):raise ValueError('Expected DLC protocol object')
    known={field['name'] for field in fields}
    if set(values)-known:raise ValueError('Unknown DLC protocol fields: '+repr(set(values)-known))
    result=[]
    for field in fields:
        value=values.get(field['name'])
        forced=isinstance(value,dict) and value.get('__force__') is True
        if forced:value=value['value']
        if value is None or (not forced and not value and field['tc'] not in ('11','12')):continue
        result.append(_value(field['tag'],field['tc'],value,depth+1))
    return b''.join(result)


def encode(op,fields):
    spec=schemas()['sc'].get(str(op))
    if spec is None:raise ValueError('Unknown DLC protocol message: '+str(op))
    return w_sbeg(0)+_body(spec['fields'],fields,0)+w_send()
