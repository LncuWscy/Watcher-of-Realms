
import io,re
p=r"D:\Yx\WOR\_tools\global54_localization.lua"
s=io.open(p,encoding="utf-8").read()
i=s.find('["Awakening"]=')
print(s[i:i+500])
