from .config import FEE_RATE, TAX_STOCK, TAX_ETF

def round_trip_cost(buy: float, sell: float, qty: int, is_etf: bool) -> float:
    """一買一賣總成本（手續費兩次＋證交稅賣出一次）。"""
    tax = TAX_ETF if is_etf else TAX_STOCK
    return (buy + sell) * qty * FEE_RATE + sell * qty * tax

def net_pnl(buy: float, sell: float, qty: int, is_etf: bool) -> float:
    return (sell - buy) * qty - round_trip_cost(buy, sell, qty, is_etf)
