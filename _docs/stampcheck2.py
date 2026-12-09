import json
d = json.load(open(r'D:\Yx\WOR\dlc-delivery.json', encoding='utf-8'))
files = d['files']
hits = [k for k in files if 'OneYearLogin' in k or 'login_fire' in k or 'BG_OneYear' in k]
print('exact hits', hits)
print('total files', len(files))