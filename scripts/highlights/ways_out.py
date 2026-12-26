"""One line in the log for each time that a program of the reel uses something else than what was asked for: a "way out" (README, "Ways out"). The job reads the lines of its
programs (`told` in modal/fastreel.py) and puts them into "fallbacks" in reel.json. Only what a player can see or hear belongs here."""
import json, re

MARK = 'WAY OUT '
# The folders of a path in a text. Between quotes: all up to the last "/" before the same quote. Without quotes: each folder up to its "/"; a folder can have spaces and an
# apostrophe in its name, and the name of a file ends the path (else "/a/b.json and 3/4" would lose "b.json and 3").
_WORD = r"(?:[^/\s'\":,;()]|(?<=\w)'(?=\w))+"; _FILE = r'\S*\.(?:jsonl?|np[yz]|mp[34]|mov|m4[av]|wav|png|jpe?g|txt|log|py|onnx|[ot]tf|done)\s'
FOLDERS = ((r'"/[^"\n]*/', '"'), (r"(?<!\w)'/[^'\n]*/", "'"), (rf"(?<![\w/:])/(?:(?:(?!{_FILE}){_WORD} +)*{_WORD}/)+", ''))


def say(step, used, why):
    """step: the word for the list; used: what the reel has now; why: the reason, with the clip or the file it is about. No name of a player,
    and of a path only its last name: the folders of a computer can carry the name of a person, and reel.json goes to the store."""
    why = str(why)
    for folders, left in FOLDERS: why = re.sub(folders, left, why)
    print(MARK + json.dumps({'step': step, 'used': used, 'why': why}), flush=True)
