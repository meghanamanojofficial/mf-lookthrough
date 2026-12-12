import pandas as pd, pytest
from mflt import disclosure as D


def _sheet(tmp_path, pct):
    rows = [
        ["Some Fund", None, None, None, None],
        ["Name of the Instrument", "ISIN", "Industry / Rating", "Market Value", "% to Net Assets"],
        ["Equity & Equity related", None, None, None, None],
        ["HDFC BANK LIMITED", "INE040A01034", "Banks", 100, pct[0]],
        ["Infosys Ltd.", "INE009A01021", "IT - Software", 80, pct[1]],
        ["Alphabet Inc", "US02079K3059", "Foreign equity", 50, pct[2]],
        ["7.1% GOI 2034", "IN0020240019", "Sovereign", 40, pct[3]],
        ["Some NCD", "INE001A07ZZ1", "CRISIL AAA", 10, pct[4]],
        ["TREPS", None, None, 5, pct[5]],
    ]
    p = tmp_path / "f.xlsx"
    pd.DataFrame(rows).to_excel(p, header=False, index=False)
    return str(p)


@pytest.mark.parametrize("scale", [1, 0.01])  # percent or fraction-of-NAV files
def test_parse_keeps_indian_equity_only(tmp_path, scale):
    pct = [x * scale for x in (30, 25, 20, 15, 5, 5)]
    h = D.parse_disclosure(_sheet(tmp_path, pct), 0, "F")
    assert list(h["isin"]) == ["INE040A01034", "INE009A01021"]
    assert h["weight"].tolist() == pytest.approx([30, 25])
    assert h.loc[0, "stock"] == "HDFC BANK" and h.loc[1, "stock"] == "Infosys"


def test_classify_mcap_and_sector():
    h = pd.DataFrame({"isin": ["L", "M", "S"], "stock": ["l", "m", "s"], "industry": ["Banks", "Auto Components", "Industrial Products"]})
    n100 = pd.DataFrame({"ISIN Code": ["L"]})
    m150 = pd.DataFrame({"ISIN Code": ["M"]})
    n500 = pd.DataFrame({"ISIN Code": ["L", "M"], "Industry": ["Financial Services", "Automobile and Auto Components"]})
    out = D.classify(h, n100, m150, n500)
    assert out["mcap"].tolist() == ["Large", "Mid", "Small"]
    assert out["sector"].tolist() == ["Financial Services", "Automobile and Auto Components", "Capital Goods"]
