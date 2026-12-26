"""選項與統計公式使用既有詞組和實際發現區機率。"""

from inspect import signature

import numpy as np

from qimen_lab.bridge import Question, project
from qimen_lab.data.splits import load
from qimen_lab.natal.moments import asdate
from qimen_lab.research.controls import with_offsets
from qimen_lab.research.execution import load_oof
from qimen_lab.terminal import PLAN
from qimen_lab.terminal.contest_eval import calibration, costs, shifts
from qimen_lab.terminal.options import options_only
from qimen_lab.terminal.projection import events, probabilities
from qimen_lab.terminal.transfer import M, S, move, subject, translate


def test_strict_option_support_and_no_synthetic_clock():
    assert list(signature(options_only).parameters) == ["options", "stem"]
    assert signature(options_only).parameters["stem"].kind.name == "KEYWORD_ONLY"
    d = load("annual").iloc[0]
    stamp = asdate(int(d.date)).isoformat()
    c = subject(dict(datetime=stamp, gender="", source_clock=stamp))
    assert c and not c.clocks and c.age(d.event_year) == d.age
    assert events(options_only(["父親是演員", "律師"]), c)[0] is None
    assert events(options_only(["律師、醫師", "運動員"]), c)[0] is None
    assert events(options_only(["教師", "從未結婚"]), c)[0] is None
    assert events(options_only(["身故", "母亡"]), c)[0] is None
    assert events(options_only(["演員", stamp]), c)[0] is None
    assert (
        events(options_only([f"{int(d.event_year)}年身故", "60歲前去世"]), c)[0]
        is not None
    )
    assert (
        events(options_only([f"{int(d.event_year) - 5}年身故", "60歲前去世"]), c)[0]
        is None
    )
    days = {move(c.day, v) for v in PLAN["shifts"]}
    assert len(days) == 9 and all(
        t.month == c.day.month and t.year == c.day.year for t in days
    )


def test_exact_event_composition_matches_independent_bridge():
    d = with_offsets("occupation")
    p = load_oof("occupation", d)
    r = d[d.fold >= 0].iloc[0]
    sid = str(r.uid)
    c = subject(dict(datetime=asdate(int(r.date)).isoformat(), gender=""))
    values = p["R2-standard"].to_numpy()[: M * S].reshape(M, S)
    values = values.copy()
    values[:3] = r.p0
    parsed = options_only(["演員", "非演員"])
    mapping, _ = events(parsed, c)
    actual = probabilities(
        sid,
        parsed.semantic.surface,
        mapping,
        {(sid, "occupation", 0): values[..., None]},
    )
    prior = parsed.semantic.surface + np.log([r.p0, 1 - r.p0])
    q = Question(parsed.semantic.statements, tuple(prior))
    for i in range(3, M):
        for j in (0, S - 1):
            projected = project(q, lambda a: (a.domain, r.p0, values[i, j]))
            assert projected.supported
            np.testing.assert_allclose(projected.probabilities, actual[i, j])
    np.testing.assert_allclose(actual[2], 0.5)
    neutral = probabilities(sid, parsed.semantic.surface, None, {})
    np.testing.assert_allclose(neutral[0], neutral[-1])
    placed = translate(r.p0, p.T0.to_numpy()[:S], p.T0.to_numpy()[:S], False)
    np.testing.assert_allclose(placed, r.p0)


def test_person_shared_offsets_and_multiclass_scores():
    d = load("occupation").iloc[:45]
    sid = np.repeat(d.uid.to_numpy(), 2)
    a = shifts(sid)
    assert a.shape == (1000, len(sid)) and a.min() == 1 and a.max() == 8
    assert np.array_equal(a[:, ::2], a[:, 1::2])
    assert np.array_equal(a, shifts(sid))
    y = d.role.to_numpy(int)
    p = np.full((len(d), S, 10), 0.1)
    ll, b = costs(p, y)
    np.testing.assert_allclose(ll, np.log(10))
    np.testing.assert_allclose(b, 0.9)
    assert np.isclose(calibration(p[:, 0, 0], y == 0), abs(0.1 - (y == 0).mean()))
