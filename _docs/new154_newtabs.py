# -*- coding: utf-8 -*-
import os, sys, json
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
NEW=r'D:\Yx\WOR\_docs\new154\muf'
new_tables = """BigMapAnimatedComic BigMapBubble BigMapChanneledGathering BigMapEventQuest BigMapHeroAscension BigMapMapHeros BigMapMutualEmoji BigMapQuestStep BigMapStageUnitActor BigMapThreeOptionsPick DLC108SecretStage DLC108SecretStageRecovery DLC406FogDisperses DLCBookStory DLCBookStoryGroup DLCSpecialFlagEffect DLCVideoToSound EvolutionCost GalleryPermanentbase GalleryScore GraphicGroupVoice HeroShapeEvolution HeroShapeShopRefresh LittleSkeletonBlessing LittleSkeletonBook LittleSkeletonBuildingUp LittleSkeletonHeroGallery LittleSkeletonlevel LittleSkeletonMercenary LittleSkeletonMount LittleSkeletonPoutpost LittleSkeletonQuest LittleSkeletonUnityPackage Shapecurrencydrop ShapeEvolutionTemplate ShapeHighStats ShapeStoneIcon ShapeStoneMasterAttrPool ShapeStoneQuality ShapeStoneStarWeight ShapeStoneViceAttrPool SkeletonUnit""".split()
for nm in new_tables:
    p=os.path.join(NEW,nm+'.bytes')
    b=open(p,'rb').read()
    d=delim.parse_table(b, name=nm, decode=False)
    pool=[s for s in d['pool'] if s and len(s)<40]
    print('%-32s rows=%-5s pool=%-4d %s' % (nm, d['row_count'], len(d['pool']), pool[:6]))
