"""Migration launcher policy: open only DLC after N1-1, never invent stage clears."""


def install(functions):
    if getattr(functions,'_dlc_migrated_entry',False):return
    previous_ids=functions.progressive_ids
    previous_locked=functions.progressive_locked_conditions
    def available(scores):
        return functions._normalized_stage_scores(scores).get(1001001,0)>0
    def ids(stage_scores=None):
        result=previous_ids(stage_scores)
        return sorted(set(result)|{209}) if available(stage_scores) else result
    def locked(stage_scores=None):
        result=previous_locked(stage_scores)
        if available(stage_scores):result={fid:condition for fid,condition in result.items() if fid!=209}
        return result
    functions.progressive_ids=ids
    functions.progressive_locked_conditions=locked
    functions._dlc_migrated_entry=True
    import skeleton_entry_launch
    skeleton_entry_launch.install(functions)
