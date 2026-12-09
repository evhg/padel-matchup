# Roteo against Anthropic: the benchmark

The scripts behind roadmap item 6, for a public article. The owner, 29 November 2026: Roteo for the reader, "trust but
verify", and a Substack with the full results. The owner, 30 November 2026: Roteo for all production work, Anthropic
only for this benchmark.

Rules for the article (ROADMAP.md, item 6): the metrics before the first run; the same code and the same bytes for both
services; list price on both; the test code and the raw logs published; say that we know Roteo's founders and that
nobody paid; Roteo sees the results one week before they are published.

| Script | Measures | Run | Result so far |
|---|---|---|---|
| `fair.py` | The same request bodies, byte for byte, 5 times to each service: answers, agreement, time, tokens | `modal run fair.py --stage run` | Roteo agreed with Anthropic about as often as Anthropic with itself; Roteo bills 24 more input tokens on the same bytes |
| `fair_report.py` | Every headline number of the test above, from its raw results file alone | `python3 fair_report.py results/fair-results-2026-12-02.json` | 120 of 120 on each; median 10.1 s Anthropic, 10.3 s Roteo; agreement 58% Anthropic with itself, 48% Roteo with itself, 49% across; sign test p = 0.33; $6.20 against $0.77; Roteo +24 input tokens on every call |
| `ratecurve.py` | Roteo's rate limit at 1, 2, 4 and 8 requests at a time | `modal run ratecurve.py` | 429 from about 2 at a time (29 November); Roteo doubled its limits on 30 November, so run again |
| `billing.py` | Roteo's real charge for each kind of token, from `x-roteo-cost-usd` | `modal run billing.py` | Opus 5.5: input 0.51, output 2.42, cache write 1.01, cache read 0.039 per 1M tokens; at least $0.001 a request |
| `probe.py` | Uptime and latency every 15 minutes for 4 weeks, Haiku 5.5 and Opus 5.5 on both | deployed as `kicksmash-bench-probe` | Rows in `test/bench/probe/<UTC date>.jsonl` on the store; a 402 counts as "balance" (our wallet), not as the service |
| `report_all.py` | Reproducible analyzers for `probe.py`, `ratecurve.py`, and `billing.py` raw logs | `python3 report_all.py probe\|ratecurve\|billing <path>` | Pure stdlib; emits JSON or Markdown tables for the public article (`test_bench_reports.py`) |
| `stream_ttft.py` | Streaming time to first token (TTFT), ITL, tokens/s, and +24 input-token parity on identical SSE bytes | `modal run stream_ttft.py --rounds 5` | Ready to run on Modal (`stream_ttft_helpers.py` + `test_stream_ttft.py` also cover 5-turn prompt-cache loop savings) |

`results/` holds the raw results of the run of 2 December 2026 and the manifest of the 24 frozen bodies (their names,
sizes and SHA-256 hashes; the bodies themselves hold match frames, so they stay on the store). Each row has the
service's request id. Nothing in them names a player or a venue.

Each script runs on Modal with the secrets `roteo-secret` and `anthropic-secret`. Results go to `$BENCH_OUT`
(default `bench-out/`, not in git); the frozen request bodies and their SHA-256 manifest stay on the store under
`test/bench/`. Roteo needs the user agent of Claude Code until its fix (its developer, 29 November 2026, about two
weeks); `serve_reader.ROTEO_USER_AGENT` holds it.

Still to do: the to-do list in ROADMAP.md, item 6.
