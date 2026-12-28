"""The hidden game, like the one on old phones: a snake grows with all it eats, and must bite neither a wall nor itself.

This is what happens in it. snake_view.py draws it.
"""

import random

WIDE, HIGH = 20, 15                 # the field has the shape of an old screen, four to three
LIVES = 3
TOP = 9                             # the highest speed
BEST = 5                            # high scores that are kept
WAYS = {(0, -1), (-1, 0), (1, 0), (0, 1)}

# What can be achieved: key, title, how, and whether a game has done it.
FEATS = [
    ("found", "Snake charmer", "Find the hidden game", lambda g: True),
    ("note", "First note", "Eat a note", lambda g: g.score > 0),
    ("long", "Long player", "Grow to 30 parts", lambda g: len(g.body) >= 30),
    ("fast", "Up tempo", "Reach the top speed", lambda g: g.level == TOP),
    ("clean", "Perfect pitch", "Get 100 points with all lives left", lambda g: g.score >= 100 and g.lives == LIVES),
    ("time", "Extended mix", "Play one game for 5 minutes", lambda g: g.seconds >= 300),
    ("full", "Full volume", "Fill the whole field", lambda g: g.food is None)]


class Snake:
    """One game. A place on the field is x + y * WIDE."""

    def __init__(self, chance=random):
        self.chance = chance
        self.state = "ready"        # ready, running, paused, hurt or over
        self.score, self.lives, self.steps = 0, LIVES, 0
        self.eaten = 0
        self.time = 0               # milliseconds, without the breaks
        self.food = None            # None if there is no room left for any
        self._begin()
        self._feed()

    def _begin(self):
        start = HIGH * 3 // 4 * WIDE            # below what is said in the middle
        self.body = [start + x for x in (4, 3, 2, 1)]       # its head first
        self.way, self.turns = (1, 0), []       # quick thumbs are ahead of the snake
        self.hurt = 0                           # steps since it bit something

    def _feed(self):
        free = [place for place in range(WIDE * HIGH) if place not in self.body]
        self.food = self.chance.choice(free) if free else None

    @property
    def seconds(self):
        return self.time // 1000

    @property
    def level(self):
        """It gets faster with all it eats, and each bite counts more."""
        return min(TOP, 1 + self.eaten // 5)

    @property
    def pace(self):
        """Milliseconds until the next step."""
        return 130 if self.state == "hurt" else 205 - 14 * self.level

    @property
    def visible(self):
        return self.hurt % 2 == 0               # it blinks when it was hurt

    def ahead(self, place, way):
        """The place next to another one, or None behind a wall."""
        x, y = place % WIDE + way[0], place // WIDE + way[1]
        return y * WIDE + x if 0 <= x < WIDE and 0 <= y < HIGH else None

    def turn(self, way):
        if self.state in ("ready", "paused"):
            self.state = "running"
        if self.state != "running" or len(self.turns) > 1 or way not in WAYS:
            return
        last = self.turns[-1] if self.turns else self.way
        if way != last and way != (-last[0], -last[1]):
            self.turns.append(way)

    def toggle(self):
        """Start, pause or go on."""
        self.state = {"ready": "running", "paused": "running", "running": "paused"}.get(self.state, self.state)

    def step(self):
        if self.state == "hurt":
            self.steps += 1
            self.hurt += 1
            if self.hurt < 8:
                return
            self.hurt = 0
            if not self.lives:
                self.state = "over"
            else:
                self._begin()
                if self.food in self.body:
                    self._feed()
                self.state = "ready"
        if self.state != "running":
            return
        self.time += self.pace
        self.steps += 1
        if self.turns:
            self.way = self.turns.pop(0)
        head = self.ahead(self.body[0], self.way)
        # The end of its tail moves on in the same moment.
        if head is None or head in self.body[:-1]:
            self.lives -= 1
            self.state = "hurt"
            return
        self.body.insert(0, head)
        if head != self.food:
            self.body.pop()
        else:
            self.score += self.level
            self.eaten += 1
            self._feed()
            if self.food is None:               # all of the field is snake
                self.state = "over"


class Initials:
    """The three letters for a new high score, from a board of keys like on the machines in an arcade."""

    MOST, WIDE = 3, 7
    KEYS = [*"ABCDEFGHIJKLMNOPQRSTUVWXYZ", "<", "OK"]

    def __init__(self, before=""):
        self.text = before
        self.at = len(self.KEYS) - 1 if before else 0
        self.fresh = True           # the first letter takes the place of the old ones

    def move(self, x, y):
        row, column = divmod(self.at, self.WIDE)
        rows = len(self.KEYS) // self.WIDE
        self.at = (row + y) % rows * self.WIDE + (column + x) % self.WIDE

    def press(self):
        """Take the selected key. Returns True if that was OK."""
        key = self.KEYS[self.at]
        if key == "<":
            self.delete()
        elif key != "OK":
            self.text = (("" if self.fresh else self.text) + key)[:self.MOST]
            self.fresh = False
            if len(self.text) == self.MOST:
                self.at = len(self.KEYS) - 1
        return key == "OK"

    def delete(self):
        """Returns False if there was nothing left."""
        self.fresh = False
        if not self.text:
            return False
        self.text = self.text[:-1]
        return True


def place(scores, points):
    """The place of so many points among the high scores, from 0, or None if they are not high enough."""
    at = sum(1 for _who, best, _seconds in scores if best >= points)
    return at if points and at < BEST else None
