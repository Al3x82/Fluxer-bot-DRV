LEVEL_THRESHOLDS = [
    (1, "Scheggia", 0),
    (2, "Falcetto", 200),
    (3, "Roncola", 500),
    (4, "Falce", 1000),
    (5, "Mannaia",1700),
    (6, "Aratro", 2700),
    (7, "Mietitrebbia", 4000),
    (8, "Trebbia Infernale", 5700),
    (9, "Flagello dei Campi", 7700),
    (10, "Leggenda DRV", 10000),
]


def level_for_xp(xp):
    level = 1

    for candidate, _name, threshold in LEVEL_THRESHOLDS:
        if xp >= threshold:
            level = candidate
        else:
            break

    return level


def level_name(level):
    for candidate, name, _threshold in LEVEL_THRESHOLDS:
        if candidate == level:
            return name

    return "Sconosciuto"


def level_name_for_xp(xp):
    return level_name(level_for_xp(xp))
