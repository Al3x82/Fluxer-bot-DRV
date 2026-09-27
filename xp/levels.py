LEVEL_THRESHOLDS = [
    (1, 0),
    (2, 100),
    (3, 250),
    (4, 500),
    (5, 900),
    (6, 1400),
    (7, 2000),
    (8, 2800),
    (9, 3800),
    (10, 5000),
]


def level_for_xp(xp):
    level = 1
    for candidate, threshold in LEVEL_THRESHOLDS:
        if xp >= threshold:
            level = candidate
        else:
            break
    return level
