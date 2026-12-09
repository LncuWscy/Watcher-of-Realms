import json
d = json.load(open(r'D:\Yx\WOR\_docs\asset_diff.json', encoding='utf-8'))
for k in d['added']:
    kl = k.lower()
    if 'loading' in kl or 'login' in kl or 'splash' in kl:
        print('ADDED', k)
print('--- changed ---')
for k in d['changed']:
    kl = k.lower()
    if 'loading' in kl or 'login' in kl or 'splash' in kl:
        print('CHG', k)