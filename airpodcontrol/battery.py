"""When a battery is low enough to say so, and saying it only once."""

LOW, CRITICAL = 20, 10
_RECOVERED = 25  # so that hovering around 20% is one warning, not many


class Watcher:
    def __init__(self):
        self.said = {}  # part -> the lowest step already mentioned

    def look(self, levels):
        """(None, "low" or "critical" for the icon; a message or None)."""
        steps, news = {}, {}
        for part, now in levels.items():
            level = now["level"]
            if level is None or now.get("old"):
                continue  # not heard from just now, so nothing new to say
            if now["charging"] or level >= _RECOVERED:
                self.said.pop(part, None)
            if now["charging"] or level > LOW:
                continue
            steps[part] = step = CRITICAL if level <= CRITICAL else LOW
            if step < self.said.get(part, 100):
                self.said[part] = step
                news[part] = level
        badge = "critical" if CRITICAL in steps.values() else "low" if steps else None
        return badge, self._words(news)

    @staticmethod
    def _words(news):
        if not news:
            return None
        said = []
        if "left" in news and "right" in news:
            low, high = sorted((news.pop("left"), news.pop("right")))
            said.append(f"Both AirPods are at {low}%" if low == high else f"AirPods are at {low}% and {high}%")
        names = {"left": "Left AirPod is", "right": "Right AirPod is", "case": "The case is", "both": "AirPods are"}
        said += [f"{names[part]} at {level}%" for part, level in news.items()]
        return ". ".join(said)
