"""Install only the accepted entry/info surface, never unfinished map handlers."""
from pathlib import Path
import hashlib
import json
import os

ROOT=Path(__file__).resolve().parent.parent


def install(functions):
    if ROOT.name=='cxswz_dlc_validation' and os.environ.get('WOR_SKELETON_FULL_VALIDATION')=='1':return
    import handlers,skeleton_handlers
    folder=ROOT/'_docs/compatible-extensions/skeleton-entry'
    document=json.loads((folder/'delivery.json').read_text())
    if document.get('mode')!='entry' or document.get('revision')!=1:
        raise ValueError('Unknown skeleton entry delivery')
    for name,expected in document['files'].items():
        relative=Path(name)
        if relative.is_absolute() or '..' in relative.parts or ':' in name or '\\' in name:
            raise ValueError('Invalid skeleton entry delivery member')
        if hashlib.sha256((ROOT/relative).read_bytes()).hexdigest()!=expected:
            raise ValueError('Skeleton entry file changed: '+name)
    skeleton_handlers.install(handlers.HANDLERS,folder,mode='entry')
    previous_ids=functions.progressive_ids
    previous_locked=functions.progressive_locked_conditions
    def available(scores):return functions._normalized_stage_scores(scores).get(1005003,0)>0
    def ids(stage_scores=None):
        result=previous_ids(stage_scores)
        return sorted(set(result)|{216}) if available(stage_scores) else result
    def locked(stage_scores=None):
        result=previous_locked(stage_scores)
        return {fid:value for fid,value in result.items() if fid!=216} if available(stage_scores) else result
    functions.progressive_ids=ids;functions.progressive_locked_conditions=locked
