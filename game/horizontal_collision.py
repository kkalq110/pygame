"""Swept horizontal character collision with wall sliding."""

SKIN = 0.0002
EPSILON = 1e-9


def _sweep_box(position, movement, box):
    """Return the first entering face(s), excluding tangent/away contacts."""
    entry, exit_time = -float('inf'), float('inf')
    faces = []
    for axis in range(2):
        low, high = box[axis], box[axis + 2]
        origin, direction = position[axis], movement[axis]
        if abs(direction) <= EPSILON:
            # Merely touching a face must not obstruct travel along it.
            if origin <= low + EPSILON or origin >= high - EPSILON:
                return None
            continue
        if direction > 0:
            near, far, sign = (low - origin) / direction, (high - origin) / direction, -1
        else:
            near, far, sign = (high - origin) / direction, (low - origin) / direction, 1
        face = (sign, 0) if axis == 0 else (0, sign)
        if near > entry + EPSILON:
            entry, faces = near, [face]
        elif abs(near - entry) <= EPSILON:
            faces.append(face)
        exit_time = min(exit_time, far)
    if entry < -EPSILON or entry > 1 or entry >= exit_time - EPSILON:
        return None
    return max(0.0, entry), faces


def slide_move(position, movement, boxes):
    """Move a point through expanded AABBs; return position and blocking normals.

    The caller expands obstacles by the character radius. Small initial
    penetrations are corrected before sweeping so contact never traps movement.
    """
    position, remaining = list(position), list(movement)
    contacts = []
    def inside(point):
        return any(low_x < point[0] < high_x and low_y < point[1] < high_y
                   for low_x, low_y, high_x, high_y in boxes)

    if inside(position):
        # Escape the union of adjoining boxes, not an internal face where two
        # expanded platforms overlap (which would push back and forth forever).
        candidates = []
        for low_x, low_y, high_x, high_y in boxes:
            for axis, coordinate in ((0, low_x-SKIN), (0, high_x+SKIN),
                                     (1, low_y-SKIN), (1, high_y+SKIN)):
                candidate = list(position)
                candidate[axis] = coordinate
                if not inside(candidate):
                    candidates.append((abs(coordinate-position[axis]), axis, candidate))
        _, axis, corrected = min(candidates, key=lambda candidate: candidate[0])
        sign = 1 if corrected[axis] > position[axis] else -1
        normal = (sign, 0) if axis == 0 else (0, sign)
        position = corrected
        contacts.append(normal)
        inward = sum(remaining[axis] * normal[axis] for axis in range(2))
        if inward < 0:
            for axis in range(2):
                remaining[axis] -= normal[axis] * inward

    # A second collision may occur while sliding into an adjoining wall.
    for _ in range(4):
        if max(abs(value) for value in remaining) <= EPSILON:
            break
        first, normals = 1.0, []
        for box in boxes:
            hit = _sweep_box(position, remaining, box)
            if hit is None:
                continue
            fraction, faces = hit
            if fraction < first - EPSILON:
                first, normals = fraction, list(faces)
            elif abs(fraction - first) <= EPSILON:
                normals.extend(faces)
        for axis in range(2):
            position[axis] += remaining[axis] * first
            remaining[axis] *= 1.0 - first
        if not normals:
            break
        for normal in set(normals):
            contacts.append(normal)
            inward = sum(remaining[axis] * normal[axis] for axis in range(2))
            for axis in range(2):
                position[axis] += normal[axis] * SKIN
                if inward < 0:
                    remaining[axis] -= normal[axis] * inward
    return tuple(position), contacts
