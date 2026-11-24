import pytest


def test_accuracy_counts_points_equally_and_excludes_invalid_outputs(store, grid):
    run_id = store.create(grid, "demo", 2, 3)
    store.set_state(run_id, "running")
    first = store.claim(run_id)
    store.settle(first, {"status": "ok", "label": first["truth"], "input_tokens": 50, "output_tokens": 1}, .5)
    second = store.claim(run_id)
    store.settle(second, {"status": "ok", "label": 1 - second["truth"], "input_tokens": 51, "output_tokens": 1}, .5)
    invalid = store.claim(run_id)
    store.settle(invalid, {"status": "invalid", "input_tokens": 53}, .5)
    with store.db:
        store.db.execute('UPDATE points SET weight=1 WHERE run_id=? AND idx=?', (run_id, first['idx']))
        store.db.execute('UPDATE points SET weight=.5 WHERE run_id=? AND idx=?', (run_id, second['idx']))
    metrics = store.summary(run_id)
    assert metrics["accuracy"] == .5
    assert metrics["valid"] == 2 and metrics["errors"] == 1 and metrics["processed"] == 3
    assert metrics["tokens"] == 156 and metrics["unknown_usage"] == 1
    # The headline accuracy stays unweighted; the area-weighted score is reported next to it.
    assert metrics["metrics"]["area_weighted_accuracy"] == pytest.approx(1 / 1.5)


def scored_run(store, grid, cases):
    """Settle a run point by point. Each case is (truth, label or None for an invalid reply, weight)."""
    run_id = store.create(grid, "demo", 10, len(cases))
    with store.db:
        for ordinal, (truth, _, weight) in enumerate(cases):
            store.db.execute("UPDATE points SET truth=?, weight=? WHERE run_id=? AND ordinal=?",
                             (truth, weight, run_id, ordinal))
    store.set_state(run_id, "running")
    for truth, label, _ in cases:
        point = store.claim(run_id)
        assert point["truth"] == truth
        store.settle(point, {"status": "invalid"} if label is None else {"status": "ok", "label": label}, .1)
    return store.summary(run_id)


def test_summary_metrics_on_a_hand_built_case(store, grid):
    summary = scored_run(store, grid, [
        (1, 1, 1.0),    # land, answered Land
        (1, 0, .5),     # land, answered Water
        (0, 0, .25),    # water, answered Water
        (0, 0, .25),    # water, answered Water
        (0, 1, 1.0),    # water, answered Land
        (1, None, 1.0),  # invalid replies count toward no score
    ])
    assert summary["valid"] == 5 and summary["errors"] == 1
    assert summary["accuracy"] == pytest.approx(3 / 5)
    assert summary["metrics"] == pytest.approx({
        "area_weighted_accuracy": 1.5 / 3.0,
        "land_recall": 1 / 2,
        "water_recall": 2 / 3,
        "balanced_accuracy": (1 / 2 + 2 / 3) / 2,
    })


@pytest.mark.parametrize("cases,expected", [
    # No valid answer at all: nothing is defined.
    ([(1, None, 1.0), (0, None, 1.0)],
     {"area_weighted_accuracy": None, "land_recall": None, "water_recall": None, "balanced_accuracy": None}),
    # Only land points answered: water recall, and with it the balanced score, stay undefined.
    ([(1, 1, 1.0), (1, 0, 1.0), (0, None, 1.0)],
     {"area_weighted_accuracy": .5, "land_recall": .5, "water_recall": None, "balanced_accuracy": None}),
    # Only water points answered.
    ([(0, 0, 1.0), (1, None, 1.0)],
     {"area_weighted_accuracy": 1.0, "land_recall": None, "water_recall": 1.0, "balanced_accuracy": None}),
    # Every answer wrong is a defined zero, not an undefined score.
    ([(1, 0, 1.0), (0, 1, 1.0)],
     {"area_weighted_accuracy": 0.0, "land_recall": 0.0, "water_recall": 0.0, "balanced_accuracy": 0.0}),
])
def test_summary_metrics_are_none_when_undefined(store, grid, cases, expected):
    summary = scored_run(store, grid, cases)
    assert summary["metrics"] == expected
    assert summary["accuracy"] == (None if expected["area_weighted_accuracy"] is None
                                   else pytest.approx(expected["area_weighted_accuracy"]))


def test_summary_has_the_same_keys_with_and_without_valid_answers(store, grid):
    # Regression: intermediate counters must not leak into the summary when no answer is valid.
    unanswered = scored_run(store, grid, [(1, None, 1.0), (0, None, 1.0)])
    answered = scored_run(store, grid, [(1, 1, 1.0), (0, 0, 1.0)])
    assert set(unanswered) == set(answered)
