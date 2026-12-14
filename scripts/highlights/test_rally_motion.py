"""Unit tests for pure helpers in scripts/highlights/rally_motion.py. usage: python3 -I scripts/highlights/test_rally_motion.py"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rally_motion as rm

CHECKS = 0


def check(cond, msg=''):
    global CHECKS
    CHECKS += 1
    assert cond, msg


# 1. court_x_bounds shrinks inward from walls (excludes outside-the-fence spectators) and widens toward camera.
lx_far, rx_far = rm.court_x_bounds(500.0)
lx_net, rx_net = rm.court_x_bounds(570.0)
lx_near, rx_near = rm.court_x_bounds(850.0)
check(lx_far > 735.0 and rx_far < 1180.0, (lx_far, rx_far))
check(lx_net > 510.0 and rx_net < 1404.0, (lx_net, rx_net))
check((rx_near - lx_near) > (rx_net - lx_net) > (rx_far - lx_far), (lx_far, rx_far, lx_net, rx_net, lx_near, rx_near))

# 2. summarize_motion_series distinguishes an active rally from an empty court.
active = rm.summarize_motion_series(
    court_fracs=[0.025, 0.042, 0.055, 0.038, 0.060, 0.030],
    near_fracs=[0.030, 0.050, 0.065, 0.045, 0.070, 0.035],
    far_fracs=[0.010, 0.018, 0.022, 0.015, 0.025, 0.012],
    air_fracs=[0.004, 0.009, 0.015, 0.008, 0.012, 0.005],
    sharp_fracs=[0.005, 0.012, 0.018, 0.010, 0.016, 0.006],
)
empty = rm.summarize_motion_series(
    court_fracs=[0.001, 0.002, 0.001, 0.002, 0.001, 0.001],
    near_fracs=[0.001, 0.002, 0.001, 0.001, 0.001, 0.001],
    far_fracs=[0.001, 0.001, 0.001, 0.002, 0.001, 0.001],
    air_fracs=[0.000, 0.001, 0.000, 0.001, 0.000, 0.000],
    sharp_fracs=[0.000, 0.000, 0.001, 0.000, 0.000, 0.000],
)
check(active['pairs'] == 6 and active['court_p80'] >= 0.05 and active['fast_spikes'] == 4 and active['active_frac'] == 1.0, active)
check(empty['pairs'] == 6 and empty['court_p80'] <= 0.002 and empty['fast_spikes'] == 0 and empty['active_frac'] == 0.0, empty)
check(rm.summarize_motion_series([], [], [], [], [])['pairs'] == 0, 'empty series')

# 3. filter_motion_rallies drops empty court AND net handshakes/chats (near_p80 < 0.0035 even with high far_p80),
#    while keeping quiet real rallies (near_p80 = 0.0056) and unmeasured rallies.
rallies = [
    {'serve_t': 100.0, 'dead_t': 110.0},
    {'serve_t': 200.0, 'dead_t': 208.0},     # quiet real rally (Step AH19a min decided near_p80 = 0.00559) -> KEEP
    {'serve_t': 2649.7, 'dead_t': 2657.4},   # end-of-set racket taps (near_p80=0.00038, far_p80=0.076) -> DROP
    {'serve_t': 3840.4, 'dead_t': 3848.0},   # empty court (near_p80=0.0) -> DROP
    {'serve_t': 4000.0, 'dead_t': 4010.0},   # unmeasured -> kept conservatively
]
m_rows = [
    {'serve_t': 100.0, **active},
    {'serve_t': 200.0, 'pairs': 6, 'court_p80': 0.0048, 'court_max': 0.0090, 'near_p80': 0.00559, 'far_p80': 0.003},
    {'serve_t': 2649.7, 'pairs': 6, 'court_p80': 0.0121, 'court_max': 0.0166, 'near_p80': 0.00038, 'far_p80': 0.0762},
    {'serve_t': 3840.4, **empty},
]
flt = rm.filter_motion_rallies(rallies, m_rows)
check(flt['dropped_motion'] == 2 and flt['dropped_ts'] == [2649.7, 3840.4], flt)
check([r['serve_t'] for r in flt['rallies']] == [100.0, 200.0, 4000.0], flt)

print('ok', CHECKS, 'checks')
