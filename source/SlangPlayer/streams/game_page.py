"""The hidden game on the screen, from its first step to the initials of a high score."""

from . import snake
from .snake import FEATS, Initials, Snake


class GamePage:
    """behind is a picture of what the game lies on. Nothing of a game is kept when it is left."""

    def __init__(self, app, behind):
        self.app, self.store, self.behind = app, app.store, behind
        self.first = "found" not in self.store.feats        # it was found just now
        self.start()

    def start(self):
        self.game, self.initials, self.new = Snake(), None, None
        self.due = None             # when the snake takes its next step
        self.achieve()

    @property
    def running(self):
        return self.game.state in ("running", "hurt")

    def tick(self, now):
        """Take the next step when it is time. Returns how long that is to wait for."""
        if not self.running:
            self.due = None
            return 1
        if self.due is None:
            self.due = now + self.game.pace / 1000
        if now >= self.due:
            self.game.step()
            self.app.dirty = True
            self.achieve()
            if self.game.state == "over":
                self.finish()
            # Steps are evenly spaced, but if one was late, the next is not too soon after it.
            self.due = max(self.due, now - .02) + self.game.pace / 1000
        return max(0, self.due - now)

    def achieve(self):
        new = [(key, title) for key, title, _how, done in FEATS if key not in self.store.feats and done(self.game)]
        if new:
            self.store.feats += [key for key, _title in new]
            self.app.looks.themes.found = True
            self.app.say("Achievement: " + ", ".join(title for _key, title in new))
            self.app.save()

    def finish(self):
        """Put the result among the high scores, if it is one, and ask whose it is."""
        scores, game = self.store.scores, self.game
        self.new = snake.place(scores, game.score)
        if self.new is not None:
            # It is saved now, as the app may be closed before the letters are chosen.
            scores.insert(self.new, [self.store.initials, game.score, game.seconds])
            del scores[snake.BEST:]
            self.app.save()
            self.initials = Initials(self.store.initials)

    def name_it(self):
        typed, self.initials = self.initials.text, None
        if typed:
            self.store.scores[self.new][0] = self.store.initials = typed
            self.app.save()

    def pause(self):
        if self.game.state == "running":
            self.game.toggle()

    # -- buttons -----------------------------------------------------------

    def move(self, x, y):
        if self.initials:
            self.initials.move(x, y)
        else:
            self.game.turn((x, y))

    def button(self, name):
        initials = self.initials
        if name == "A" and initials:
            if initials.press():
                self.name_it()
        elif name == "START" and initials:
            self.name_it()
        elif name in ("A", "START"):
            self.first = False
            if self.game.state == "over":
                self.start()
            else:
                self.game.toggle()
        elif name in ("B", "SELECT", "MENU"):
            if initials:
                if name != "B" or not initials.delete():
                    self.initials = None
            elif self.game.state == "running":      # a thumb may have slipped
                self.game.toggle()
            else:
                self.app.close_game()

    # -- drawing -----------------------------------------------------------

    def draw(self):
        screen = self.app.screen
        screen.g.begin(self.behind)
        screen.dim(60 if self.behind else 85)
        if self.initials:
            screen.snakes.draw_initials(self.initials, self.game)
        else:
            screen.snakes.draw(self.game, self.store.scores, self.app.message, self.first, self.new)
