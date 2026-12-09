
import sys, json
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
import delim
raw = open(r"D:\Yx\WOR\_docs\muf\AllLanguageCN.bytes","rb").read()
print("size", len(raw))
t = delim.parse_table(raw, name="AllLanguageCN")
print("keys", list(t.keys()))
rows = t.get("rows") or []
print("rows", len(rows))
if rows:
    print(json.dumps(rows[0], ensure_ascii=False)[:800])
    print(json.dumps(rows[1], ensure_ascii=False)[:800])
