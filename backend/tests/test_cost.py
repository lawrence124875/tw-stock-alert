from twalert.cost import net_pnl

def test_stock_tax():
    assert round(net_pnl(100, 100, 1000, False), 2) == -(200000*0.001425 + 100000*0.003)

def test_etf_tax_lower():
    assert net_pnl(100, 100, 1000, True) > net_pnl(100, 100, 1000, False)
