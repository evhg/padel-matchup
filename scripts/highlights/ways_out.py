"""One line in the log for each time that a program of the reel uses something else than what was asked for: a "way out" (README, "Ways out"). The job reads the lines of its
programs (`told` in modal/fastreel.py) and puts them into "fallbacks" in reel.json. Only what a player can see or hear belongs here."""
import json

MARK = 'WAY OUT '


def say(step, used, why):
    """step: the word for the list; used: what the reel has now; why: the reason, with the clip or the file it is about. No name of a player."""
    print(MARK + json.dumps({'step': step, 'used': used, 'why': str(why)}), flush=True)
