"""Who won a point, from the answers to a referee's three questions (roadmap item 5, the point-end reader). The model
answers narrow questions about small 4K crops; this file, not the model, applies the padel rules. Pure, no imports.

The three questions:
1. last_team: the team that hit the ball last ('A' or 'B').
2. first_touch: what the ball touched first after that hit:
   'net'          the net (a ball that touches the net and goes over is still in play: answer 'floor_in')
   'wall_direct'  the glass or the fence before any bounce in the other half
   'floor_out'    the floor outside the court (only through an open side or a door), or the hitter's own half
   'floor_in'     the floor of the other half
   'player'       the body of a player of the other team before a bounce (that player's team loses)
3. returned: after a 'floor_in', did the other team play the ball back before its second bounce? A ball that hits
   the glass or the fence after the bounce is still in play, so the question is only about the second bounce.
Any answer None or 'unsure' gives 'unsure': a close call at the far line can fall between two frames at 60 fps, and
"not sure" is a correct answer there (the score engine then decides from the structure of the game, or shows no score).

A serve has its own rule: a fault loses the point only when it is the second one (a double fault), so `decide` takes
`serve_fault` for that case and nothing else. A first-serve fault is not the end of a point.
"""

TOUCHES = ('net', 'wall_direct', 'floor_out', 'floor_in', 'player')


def other(team):
    return {'A': 'B', 'B': 'A'}.get(team)


def decide(last_team, first_touch, returned=None, serve_fault=False):
    """The winning team ('A' or 'B'), 'unsure', or 'play on' (the ball was returned in time: the point did not end
    with this shot, so the moments were wrong). Pure."""
    if last_team not in ('A', 'B'): return 'unsure'
    if serve_fault: return other(last_team)                  # the second fault of the server: the receivers win
    if first_touch in ('net', 'wall_direct', 'floor_out'): return other(last_team)
    if first_touch == 'player': return last_team              # the ball hit an opponent before a bounce
    if first_touch == 'floor_in':
        if returned is False: return last_team
        if returned is True: return 'play on'
    return 'unsure'


def explain(last_team, first_touch, returned=None, serve_fault=False):
    """One line for a person: why `decide` says what it says."""
    w = decide(last_team, first_touch, returned, serve_fault)
    if w == 'unsure': return 'unsure: an answer is missing'
    if serve_fault: return f'{w} won: double fault by {last_team}'
    why = {'net': 'into the net', 'wall_direct': 'onto the glass or the fence before a bounce', 'floor_out': 'out of the court',
           'player': 'onto an opponent', 'floor_in': 'in, and not returned' if returned is False else 'in, and returned'}[first_touch]
    return 'play on: the ball was returned' if w == 'play on' else f'{w} won: {last_team} hit it {why}'
