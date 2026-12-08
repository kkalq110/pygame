"""Frame-independent ticks evenly distributed inside an active hitbox window."""


def evenly_spaced_tick(start, end, count, index):
    """Place one tick in the middle of each equal-duration time slice.

    Midpoints keep the first/last hit inside the lifetime instead of firing at
    an expired hitbox boundary. Fixed tick IDs also permit catch-up on slow frames.
    """
    if count <= 0 or not 0 <= index < count or end <= start:
        raise ValueError('A tick needs a positive lifetime/count and valid index')
    return start + (index + .5) * (end-start) / count
