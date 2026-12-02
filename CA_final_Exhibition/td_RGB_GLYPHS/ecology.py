"""Small seed adapter and offline reference; the live world runs on the GPU."""
import numpy as np
import rgb_ca


def next_tick(tick):
    # Only consecutive operations are compared; bound the GPU float identifier.
    return (tick + 1) % 1024


def seed_for(record, sequence):
    mapping = rgb_ca.map_rgb(record['rgb'], sequence)
    return np.asarray(rgb_ca.generate_seed(mapping['seed_id']), np.uint8), mapping


def positions(sequence, copies, width, height):
    if not 1 <= copies <= 8 or min(width, height) < 40:
        raise ValueError('Need 1..8 stamps and at least 40 cells per dimension')
    return [(1 + (sequence * 73 + i * 137) % (width - 37),
             1 + (sequence * 151 + i * 83) % (height - 37)) for i in range(copies)]


def pending(records, seen):
    known = set(seen)
    result = []
    for index, record in enumerate(records):
        identity = record['observation_id']
        if identity not in known:
            result.append((index, record))
            known.add(identity)
    return result


def step_reference(state, birth, survival):
    a = np.asarray(state, np.uint8)
    if a.ndim != 2 or not np.isin(a, [0, 1]).all():
        raise ValueError('Expected a binary 2D array')
    h, w = a.shape
    pad = np.pad(a, 1)
    n = sum(pad[y:y+h, x:x+w] for y in range(3) for x in range(3) if (y, x) != (1, 1))
    out = np.where(a, np.isin(n, survival), np.isin(n, birth)).astype(np.uint8)
    out[[0, -1], :] = 0
    out[:, [0, -1]] = 0
    return out
