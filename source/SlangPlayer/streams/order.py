"""Which song of a list comes next."""

import random

KEPT = 3            # rounds of a shuffled list that can be gone back through


def mixed(songs):
    """The same songs for the next time around. None of them comes again too soon after the last time."""
    count = len(songs)
    far = min(count, max(3 if count > 3 else 2, count // 3))
    ready, later, out = songs[:count - far + 1], songs[count - far + 1:], []
    while ready:
        at = random.randrange(len(ready))
        ready[at], ready[-1] = ready[-1], ready[at]
        out.append(ready.pop())
        if later:
            ready.append(later.pop(0))
    return out


class Order:
    """A way through a list, by the places of its songs. If it is shuffled, all of them come once before any comes
    again, and going back leads to what was heard before."""

    def __init__(self, count, first=0, shuffled=False):
        self.count, self.shuffled = count, shuffled
        self.way, self.at = list(range(count)), first
        if shuffled:
            self.way.remove(first)
            random.shuffle(self.way)
            self.way.insert(0, first)
            self.at = 0

    @property
    def now(self):
        return self.way[self.at]

    def step(self, by, ends=False):
        """Go to the next song, or by -1 to the one before. Returns False if the list ends there."""
        at = self.at + by
        if not 0 <= at < len(self.way):
            if ends:
                return False
            if not self.shuffled:
                at %= self.count
            elif by > 0:
                self.way += mixed(self.way[-self.count:])
                if len(self.way) > KEPT * self.count:
                    del self.way[:self.count]
                    at -= self.count
            else:
                self.way[:0] = mixed(self.way[self.count - 1::-1])[::-1]
                del self.way[KEPT * self.count:]
                at += self.count
        self.at = at
        return True
