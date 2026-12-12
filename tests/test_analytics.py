import numpy as np, pandas as pd, pytest
from mflt import analytics as A, demo

def test_xirr_known():
    # invest 100, get 121 after exactly 2 years (730 days -> t=2.0) => 10%
    r = A.xirr([(pd.Timestamp("2020-01-01"), -100), (pd.Timestamp("2021-12-31"), 121)])
    assert r == pytest.approx(0.10, abs=2e-3)

def test_sip_flat_nav_zero_return():
    idx = pd.bdate_range("2022-01-01", "2023-12-31")
    nav = pd.Series(10.0, index=idx)
    assert A.sip_xirr(nav, 1000) == pytest.approx(0.0, abs=1e-6)

def test_exposure_sums_to_100():
    h, am = demo.make_holdings(), demo.amounts()
    assert A.combined_exposure(h, am)["pct_of_portfolio"].sum() == pytest.approx(100, abs=1e-6)
    for col in ("sector", "mcap"):
        assert A.cut_by(h, am, col)["Portfolio"].sum() == pytest.approx(100, abs=0.1)

def test_overlap_properties():
    ov = A.overlap_matrix(demo.make_holdings())
    assert np.allclose(np.diag(ov), 100, atol=0.1)
    assert np.allclose(ov, ov.T)

def test_beta_of_benchmark_is_one():
    n = demo.make_navs(); b = [c for c in n if c.startswith("Bench")][0]
    r = A.risk_table(n[[b]], b)
    assert r.loc[b, "Beta"] == pytest.approx(1.0) and r.loc[b, "Tracking error %"] == pytest.approx(0, abs=1e-9)


def test_exposure_merges_same_isin_with_different_names():
    h = pd.DataFrame({
        "fund": ["A", "B"], "isin": ["INE040A01034"] * 2, "stock": ["HDFC Bank Ltd.", "HDFC Bank Limited"],
        "sector": ["Financial Services"] * 2, "mcap": ["Large"] * 2, "weight": [10.0, 5.0],
    })
    e = A.combined_exposure(h, {"A": 100, "B": 100})
    assert len(e) == 1 and e.loc[0, "n_funds"] == 2 and e.loc[0, "pct_of_portfolio"] == pytest.approx(100)
