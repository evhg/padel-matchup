"""The headline numbers of the byte-for-byte test (fair.py), from its raw results file alone, so anybody can check them.

usage: python3 fair_report.py results/fair-results-2026-12-02.json

Agreement: two answers to the same request body agree when both put the serve within 0.5 s of each other, or both say
there is no serve. "Anthropic against itself" compares every pair of its 5 answers to a body (10 pairs a body); "Roteo
against Anthropic" compares every Roteo answer with every Anthropic answer (25 pairs a body). A body is "more consistent"
on the service whose own pairs agree more often; the sign test counts those bodies, ties left out.
Cost: the billed tokens times each service's price for Opus 5.5, per million tokens: Anthropic's list price, and Roteo's
charge as measured from its x-roteo-cost-usd header (billing.py, 30 November 2026)."""
import itertools, json, math, statistics, sys

PRICE = {'anthropic': (4.00, 20.00), 'roteo': (0.51, 2.42)}      # $ per 1M tokens: input, output
WITHIN = 0.5


def agree(a, b):
    sa, sb = (a or {}).get('serve_t'), (b or {}).get('serve_t')
    return (sa is None and sb is None) or (sa is not None and sb is not None and abs(sa - sb) <= WITHIN)


def rate(pairs):
    pairs = list(pairs)
    return sum(agree(a, b) for a, b in pairs) / len(pairs) if pairs else float('nan')


def sign_test(wins, losses):
    """Two-sided exact sign test."""
    n, k = wins + losses, min(wins, losses)
    return min(1.0, 2 * sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n) if n else 1.0


def report(rows):
    out = {}
    for prov in ('anthropic', 'roteo'):
        r = [x for x in rows if x['prov'] == prov]; ok = [x for x in r if x['status'] == 200]
        s = sorted(x['secs'] for x in ok); tin = sum(x['usage']['input_tokens'] for x in ok); tout = sum(x['usage']['output_tokens'] for x in ok)
        pin, pout = PRICE[prov]
        out[prov] = {'calls': len(r), 'answered': len(ok), 'median_s': round(statistics.median(s), 1), 'p90_s': round(s[math.ceil(0.9 * len(s)) - 1], 1),
                     'max_s': round(s[-1], 1), 'median_input_tokens': statistics.median(x['usage']['input_tokens'] for x in ok),
                     'input_tokens': tin, 'output_tokens': tout, 'cost_usd': round(tin / 1e6 * pin + tout / 1e6 * pout, 2)}
    by = {}
    for x in rows:
        if x['status'] == 200: by.setdefault(x['name'], {}).setdefault(x['prov'], []).append(x['answer'])
    aa = [p for b in by.values() for p in itertools.combinations(b.get('anthropic', []), 2)]
    rr = [p for b in by.values() for p in itertools.combinations(b.get('roteo', []), 2)]
    ra = [p for b in by.values() for p in itertools.product(b.get('roteo', []), b.get('anthropic', []))]
    a_more = r_more = equal = 0
    for b in by.values():
        ca, cr = rate(itertools.combinations(b['anthropic'], 2)), rate(itertools.combinations(b['roteo'], 2))
        a_more += ca > cr; r_more += cr > ca; equal += ca == cr
    diffs = {x['name'] + str(x['rep']): x['usage']['input_tokens'] for x in rows if x['prov'] == 'roteo' and x['status'] == 200}
    extra = sorted({v - y['usage']['input_tokens'] for y in rows if y['prov'] == 'anthropic' and y['status'] == 200
                    for k, v in diffs.items() if k == y['name'] + str(y['rep'])})
    out['agreement'] = {'anthropic_vs_anthropic': round(rate(aa), 2), 'roteo_vs_roteo': round(rate(rr), 2), 'roteo_vs_anthropic': round(rate(ra), 2),
                        'bodies': len(by), 'anthropic_more_consistent': a_more, 'roteo_more_consistent': r_more, 'equal': equal,
                        'sign_test_p': round(sign_test(a_more, r_more), 2)}
    out['roteo_extra_input_tokens'] = extra
    return out


if __name__ == '__main__':
    print(json.dumps(report(json.load(open(sys.argv[1]))), indent=1))
