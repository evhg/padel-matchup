"""The two cards with the score of the match, just before the end card of a reel: what each one says, and its part of the reel. cards.py draws it.

  final_score   the match has a typed result (`honest.typed_score`), and every set stands there as it was typed. "FINAL SCORE" when the match is decided: every set is over, and one
                team won more of them. If not, "MATCH SCORE": as many sets for each team, or a last set that is "NOT FINISHED"
  last_score    "LAST SURE SCORE ON FILM": no such result, and a count of the games from the film (`honest.last_score`)

Never both: the typed result wins. Here is all that can be right or wrong about them without a picture, so the CI can test it. Pure, the standard library only.
"""
STAYS = 4.5               # s: how long a card stays, at least (look_plan.py: up to the next beat)
FINAL, MATCH = 'FINAL SCORE', 'MATCH SCORE'
LAST = 'LAST SURE SCORE ON FILM', 'THIS MAY NOT BE THE FINAL RESULT', 'NOT FINISHED'      # true for each film, also when points after it could not be counted, and when the film has the whole match
CARDS = {'final_score': 'finalscore', 'last_score': 'lastscore'}      # the card in points.json, the first one wins: the name of its part
NAME_LOW = 30             # the smallest letters of a name, with no space between them: what is still too long is cut


def part(points):
    """The card of this reel (points.json): -> (its key, the name of its part, the part without its picture), or None."""
    key = next((k for k in CARDS if points.get(k)), None)
    return key and (key, CARDS[key], {'kind': 'card', 'dur': STAYS, 'hold_end': True, 'to_beat': True})      # hold_end: no black picture before the end card


def _set(i, n, cells, now=False):
    return {'label': f"{'SET ' if n < 5 else 'S'}{i + 1}", 'cells': cells, 'now': now}


def _over(won, games):
    """The two cells of a set that is over: (the word, is it that of the winner). No games: WON for the winner, and no word (a dash) for a number that is not sure."""
    return [(str(games[r]) if games else 'WON' if won == r else '', won == r) for r in (0, 1)]


def last(sets, running, clock=None):
    """The words of the card with the last sure score. sets: [{"won": row or None, "games": [n, n] or None}]; running: the games of the set after them, or None;
    clock: the time of day of that point, "18:41", or None: then no word about it. "now": the set that is not finished."""
    n = len(sets) + (running is not None); cols = [_set(i, n, _over(s['won'], s['games'])) for i, s in enumerate(sets)]
    if running is not None: cols.append(_set(n - 1, n, [(str(g), True) for g in running], now=True))
    return {'head': LAST[0], 'under': f'AT {clock}' if clock else '', 'cols': cols, 'mark': LAST[2], 'foot': LAST[1]}


def final(sets, decided, open_):
    """The words of the card with the typed result (`honest.typed_score`). sets: [[games, games]], the first number is of the first team; decided: is the match over, with a winner;
    open_: the last set is not over."""
    cols = [_set(i, len(sets), _over(int(b > a), (a, b))) for i, (a, b) in enumerate(sets)]
    if open_: cols[-1] = _set(len(sets) - 1, len(sets), [(str(g), True) for g in sets[-1]], now=True)
    return {'head': FINAL if decided else MATCH, 'under': '', 'cols': cols, 'mark': LAST[2] if open_ else '', 'foot': ''}


def fit(one, two, room, width, stands, cut):
    """The names of the two teams in plates with `room` for their letters: -> (the lines of each, the size of the letters). one, two: the names on one line and on two.
    One line, then two, and what is too long for the smallest letters is cut. width(line, size), stands(lines, size), cut(line, size, room): the ruler of the drawer."""
    for rows, sizes in ((one, range(84, 55, -4)), (two, range(66, NAME_LOW - 1, -2))):
        for size in sizes:
            if all(width(s, size) <= room for lines in rows for s in lines) and all(stands(lines, size) for lines in rows): return rows, size
    return [[cut(s, NAME_LOW, room) for s in lines] for lines in two], NAME_LOW
