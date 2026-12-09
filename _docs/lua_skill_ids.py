# -*- coding: utf-8 -*-
import io, re
p = r'D:\Yx\WOR\_tools\global54_localization.lua'
s = io.open(p, encoding='utf-8').read()
i = s.find('["Skill"]')
seg = s[i:i+200]
print(seg)
# 统计 Skill 段的键
j = s.find('["BUFFAttribute"]')
seg2 = s[i:j if j>i else i+400000]
ids = re.findall(r'\["(\d+:\d+)"\]', seg2)
print('Skill entries', len(ids), ids[:20])
print('236901 in seg:', '236901' in seg2)
