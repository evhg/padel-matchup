"""One line in the log for each time that a program of the reel uses something else than what was asked for: a "way out" (README, "Ways out"). The job reads the lines of its
programs (`told` in modal/fastreel.py) and puts them into "fallbacks" in reel.json. Only what a player can see or hear belongs here."""
import json, re

MARK = 'WAY OUT '


def say(step, used, why):
    """step: the word for the list; used: what the reel has now; why: the reason, with the clip or the file it is about. No name of a player,
    and of a path only its last name: the folders of a computer can carry the name of a person, and reel.json goes to the store."""
    why = re.sub(r"(['\"])/[^'\"\n]*/", r'\1', str(why)); why = re.sub(r"(?<![\w/:])/(?:[^/\s'\":,;()]+/)+", '', why)
    print(MARK + json.dumps({'step': step, 'used': used, 'why': why}), flush=True)
