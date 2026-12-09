"""Six source-defined GoT artifact exchanges using the native shop protocol."""
import copy
import json
import os

import cfg469
import sdp
import shop_official as cache

CONFIG_PATH=os.environ.get('WOR_GOT_ARTIFACT_SHOP',
    os.path.join(os.path.dirname(__file__),'got_artifact_shop.json'))


def config():
    with open(CONFIG_PATH,encoding='utf-8') as handle:
        return json.load(handle)


def products():
    cfg=config()
    if not cfg.get('enabled'):
        return []
    out=[]
    for row in cfg['products']:
        price=row['m_PriceIdAndNum']
        if len(price)!=1 or price[0][0] not in (3159,3160) or price[0][1]!=4000:
            raise ValueError('Invalid source artifact price')
        iid=row['m_ItemId']
        out.append(dict(productId=row['m_ProductId'],productType=300,shelfId=3018,
            index=row['m_ProductIndex'],preProduct=0,putOnShelf=1,
            itemId=iid,itemNum=1,num=1,prices=[(price[0][0],price[0][1],0)],
            rewards=[(iid,1,0)],limitType=4,limitNum=1,
            beginTime=0,endTime=2145916799,storeProductId='',canBuyWithToken=1,
            buyMinLevel=1,buyMaxLevel=100,showMinLevel=1,showMaxLevel=100,
            soldOutStatus=2,name=cfg469.item_name(iid),desc='',
            icon=cfg469.item_res(iid)))
    return out


def product_ids():
    return {row['productId'] for row in products()}


def _struct(fields):
    return sdp.w_sbeg(0)+b''.join(fields)+sdp.w_send()


def _idnums(tag,rows):
    return sdp.w_vec(tag,[_struct([sdp.w_pos(0,i),sdp.w_pos(1,n),sdp.w_pos(2,p)])
                          for i,n,p in rows])


def _product(row):
    return _struct([sdp.w_pos(0,3018),sdp.w_str(1,row['name']),
        sdp.w_pos(2,row['index']),sdp.w_pos(3,0),sdp.w_pos(4,1),
        sdp.w_pos(5,0),sdp.w_pos(6,row['endTime']),sdp.w_str(10,''),
        sdp.w_pos(14,2),sdp.w_pos(15,row['itemId']),sdp.w_pos(16,1),
        _idnums(17,row['prices']),sdp.w_pos(18,4),sdp.w_pos(19,1),
        sdp.w_pos(22,1),sdp.w_pos(23,100),sdp.w_pos(24,1),sdp.w_pos(25,100),
        _idnums(28,row['rewards']),sdp.w_str(29,row['name']),
        _idnums(31,row['prices']),sdp.w_pos(36,1)])


def _replace_map(fields,tag,entries):
    """Replace only explicitly owned keys, retaining all other native fields."""
    import shop_activity
    original=cache._field(fields,tag)
    pairs=cache._pairs(fields,tag)
    merged=[(shop_activity._encode(k),shop_activity._encode(v)) for k,v in pairs
            if int(k.value) not in entries]
    merged.extend((sdp.w_pos(0,key),value) for key,value in entries.items())
    raw=sdp.w_map(tag,merged)
    replacement=cache._top(_struct([raw]))[0]
    if original is None:
        fields.append(replacement)
    else:
        fields[fields.index(original)]=replacement


def extend_record(record):
    rows=products()
    if not rows:
        return record
    import shop_activity
    cfg=config()
    fields=cache._top(record['sCommParamSdp'])
    group_pair=next((v for k,v in cache._pairs(fields,0) if int(k.value)==300),None)
    if group_pair is None:
        raise ValueError('Native event-shop product type unavailable')
    group_fields=copy.deepcopy(group_pair.value)
    product_group=cache._struct_value(cache._field(group_fields,1))
    _replace_map(product_group,0,{r['productId']:_product(r) for r in rows})
    _replace_map(fields,0,{300:_struct([shop_activity._encode(f) for f in group_fields])})
    _replace_map(fields,2,{300:_struct([sdp.w_str(0,cfg['name']),
        sdp.w_pos(1,1),sdp.w_pos(2,16)])})
    _replace_map(fields,3,{3018:_struct([sdp.w_pos(0,300),sdp.w_pos(1,0),
        sdp.w_pos(2,0),sdp.w_pos(3,1),sdp.w_pos(4,1),sdp.w_str(5,cfg['name']),
        sdp.w_vec(6,[sdp.w_pos(0,3159),sdp.w_pos(0,3160)]),sdp.w_pos(7,0),
        sdp.w_str(8,''),sdp.w_pos(10,0)])})
    out=dict(record)
    out['sCommParamSdp']=_struct([shop_activity._encode(f) for f in fields])
    return out
