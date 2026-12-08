"""One timing definition for Blender and the game; motion samples stay unchanged."""
SOURCE_IMPACT = 124 / 120
SOURCE_RISE = 8 / 30

def clamp(value):
    return max(0.0, min(1.0, value))

def smooth(value):
    value = clamp(value)
    return value * value * (3 - 2 * value)

def motion_time(elapsed, timing):
    rise, impact = timing['rise'], timing['impact']
    if elapsed < rise:
        return max(0, elapsed) / rise * SOURCE_RISE
    if elapsed < impact:
        return SOURCE_RISE + (elapsed-rise) / (impact-rise) * (SOURCE_IMPACT-SOURCE_RISE)
    return SOURCE_IMPACT + elapsed-impact

def motion_game_time(source_time, timing):
    if source_time < SOURCE_RISE:
        return source_time / SOURCE_RISE * timing['rise']
    if source_time < SOURCE_IMPACT:
        return timing['rise'] + (source_time-SOURCE_RISE) / (SOURCE_IMPACT-SOURCE_RISE) * (timing['impact']-timing['rise'])
    return timing['impact'] + source_time-SOURCE_IMPACT

def prepare_sample(elapsed, timing):
    # Sample the visible core without its old early collapse, then scale the
    # whole attached effect continuously over the reference collapse interval.
    clock = min(.60, max(0,elapsed) / timing['prepare_fade_start'] * .60)
    scale = 1-smooth((elapsed-timing['prepare_fade_start']) / (timing['prepare_end']-timing['prepare_fade_start']))
    return clock, scale
