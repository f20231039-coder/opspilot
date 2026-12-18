from opspilot.eval.compare import mean_ci, paired_bootstrap


def test_paired_bootstrap_is_deterministic_and_brackets_the_delta():
    a = {str(i): float(i % 2) for i in range(60)}           # 50%
    b = {str(i): 1.0 if i % 2 or i < 20 else 0.0 for i in range(60)}  # 10 more right
    first, again = paired_bootstrap(a, b, seed=0), paired_bootstrap(a, b, seed=0)
    assert first == again
    delta, lo, hi = first
    assert abs(delta - 10 / 60) < 1e-9 and lo <= delta <= hi and lo > 0


def test_no_difference_gives_an_interval_around_zero():
    a = {str(i): float(i % 3 == 0) for i in range(50)}
    delta, lo, hi = paired_bootstrap(a, dict(a), seed=1)
    assert delta == 0 and lo == 0 and hi == 0


def test_only_shared_items_are_compared():
    delta, _, _ = paired_bootstrap({"x": 1.0, "y": 0.0}, {"x": 1.0, "z": 1.0}, seed=0)
    assert delta == 0


def test_mean_ci():
    mean, lo, hi = mean_ci({str(i): float(i < 30) for i in range(100)}, seed=0)
    assert mean == 0.3 and lo < 0.3 < hi and hi - lo < 0.25
