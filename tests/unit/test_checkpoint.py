import pytest
from yulong.artifacts.checkpoints import parse
from yulong.core import Error


def test_contract():
    r = dict(id="r", experiment_id="e")
    c = dict(format="toy", roles=["model", "optimizer"])
    m = dict(path="state.pt", size=42, sha256="a" * 64, entry=True, roles=c["roles"])
    data = dict(
        run_id="r",
        experiment_id="e",
        format="toy",
        step=30,
        members=[m],
        schema_version=1,
        sealed=True,
    )
    assert parse(data, r, c, 30) == [m]
    for bad in [
        dict(data, members=[dict(m, roles=["model"])]),
        dict(data, sealed=False),
        dict(data, members=[dict(m, path="../state.pt")]),
        dict(data, members=[m, m]),
        dict(data, step=40),
        dict(data, run_id="foreign"),
    ]:
        with pytest.raises(Error):
            parse(bad, r, c, 30)
