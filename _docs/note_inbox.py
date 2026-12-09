# -*- coding: utf-8 -*-
import io
note = (
  '- 2026-12-06 WOR 1.6.54 回灌收尾：'
  '(1) 整表重建必须过「往返自检」（旧行重编码 == 原文件逐字节），flag=3 表（ShowMessage/Nationality）解不干净，重建会写越界池下标，客户端 ParseElement 抛 ArgumentOutOfRangeException 卡 38% 加载；'
  '(2) 客户端取头像三步：m_SkinId → m_HeroAllSkin → baseId*1000，任一步的 Skin.m_HeroHead 指向图集里不存在的 sprite 就返回空串 → 卡片空白，修法是把指针改回存在的那个（如 HeroHead_243911 → HeroHead_2439）；'
  '(3) 官方打码英雄（m_mName='******'）客户端靠语言表补名，服务端 battle_attr.hero_name 直读 cfg469 会一直是星号，要接 hero_overrides.json；'
  '(4) 判断「这英雄能不能发」不能只看 m_Type==1，还要看 Art 目录里有没有 unit_<id>_low_h.unity3d —— 2366 就是这样：type=1、有 Growing、图集有头像，但没模型，卡片必空；'
  '(5) 对账用 fastidious.gg：data-page 属性里是完整 JSON（含 extracted_hero_id），html.unescape 后 json.loads 即可。'
)
p = r'D:\Yx\WOR\procedures\_inbox.md'
io.open(p, 'a', encoding='utf-8').write(chr(10) + note + chr(10))
print('inbox updated')