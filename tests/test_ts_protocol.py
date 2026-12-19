import pytest

from chronoforge.graph.feedback import feedback
from chronoforge.timeseries.protocol import (
    KEY,
    baseline,
    freeze,
    imported,
    parse,
    profile,
    score,
)


def test_scoring():
    train = [2, 4, 3, 5, 8, 6]
    preds = baseline(train, 2, 3)
    assert preds["repeat"] == [6, 6]
    assert preds["moving_average"][0] == pytest.approx(19 / 3)
    truth = {("x", "value", "5", str(5 + i), i): y for i, y in enumerate([9, 7], 1)}
    pred = dict.fromkeys(truth, 6)
    m, _ = score(pred, truth, {"x": train})
    assert m["all"]["mae"] == 2 and m["all"]["mse"] == 5
    assert score(pred, truth, {"x": [1, 1]})[0]["all"]["mase"] is None
    with pytest.raises(ValueError):
        score({}, {}, {})
    with pytest.raises(ValueError):
        score({}, truth, {"x": train})


@pytest.mark.parametrize(
    "line",
    [
        "",
        "x,value,1,3,1,0",
        "x,value,1,2,1,NaN",
        "x,value,1,2,1,inf",
        "x,value,1,2,1,0\nx,value,1,2,1,0",
        "x,value,1,2,1",
    ],
)
def test_prediction_rejection(line):
    with pytest.raises(ValueError):
        imported(
            (",".join((*KEY, "y_pred")) + "\n" + line).encode(),
            {("x", "value", "1", "2", 1): 3},
        )


def test_dirty_data():
    groups = parse(b"time,value\n1,1\n2,\n2,3\n4,4")
    row = profile(groups)[0]
    assert row["missing"] == row["duplicates"] == 1
    with pytest.raises(ValueError):
        freeze(groups, {"horizon": 1, "window": 2})


def test_feedback():
    truth = {("x", "value", i, i + 1, 1): 1 for i in range(30)}
    spec = dict(min_blocks=5, threshold=0.5, reviewed=True)
    poor = dict.fromkeys(truth, 4)
    assert feedback(poor, truth, truth, spec)["status"] == "supported"
    assert feedback(truth, poor, truth, spec)["status"] == "refuted"
    assert (
        feedback(poor, truth, truth, {**spec, "reviewed": False})["status"]
        == "inconclusive"
    )
    with pytest.raises(ValueError):
        feedback({}, truth, truth, spec)
