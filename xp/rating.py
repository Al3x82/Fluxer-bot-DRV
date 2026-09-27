class RatingEngine:
    def __init__(self, database, config):
        cfg = config.get("rating", {})
        self.db = database
        self.enabled = bool(cfg.get("enabled", True))
        self.initial = int(cfg.get("initial", 1000))
        self.minimum = int(cfg.get("minimum", 0))
        self.maximum = int(cfg.get("maximum", 3000))

    def set(self, external_id, display_name, rating):
        if not self.enabled:
            return False

        rating = max(self.minimum, min(self.maximum, int(rating)))
        self.db.set_rating(external_id, display_name, rating)
        return True

    def change(self, external_id, display_name, delta):
        player = self.db.get_player(external_id)
        current = player["rating"] if player else self.initial
        return self.set(
            external_id,
            display_name,
            current + int(delta),
        )
