"""交易成本。法定費率（手續費 0.1425%、證交稅 股票 0.3%／ETF 0.1%）在 config.py；
券商折扣、最低手續費（整股／零股）、滑價屬個人設定，放私人 params/costs.json：
{"fee_discount": 折數, "fee_min": 整股最低, "fee_min_odd": 零股最低, "slippage": 單邊滑價比例}
沒有檔案時不打折、無最低、無滑價（＝只計法定費稅）。"""
from __future__ import annotations
from dataclasses import dataclass

from . import history as H
from .config import FEE_RATE, TAX_ETF, TAX_STOCK


@dataclass(frozen=True)
class Costs:
    fee_discount: float = 1.0
    fee_min: float = 0.0
    fee_min_odd: float = 0.0
    slippage: float = 0.0

    @property
    def fee_rate(self) -> float:
        return FEE_RATE * self.fee_discount

    def fee(self, amt: float, odd: bool = False) -> float:
        if amt <= 0:
            return 0.0
        return max(amt * self.fee_rate, self.fee_min_odd if odd else self.fee_min)

    @staticmethod
    def tax_rate(is_etf: bool) -> float:
        return TAX_ETF if is_etf else TAX_STOCK

    def buy_px(self, px: float) -> float:
        return px * (1 + self.slippage)

    def sell_px(self, px: float) -> float:
        return px * (1 - self.slippage)

    def net_ret(self, buy: float, sell: float, is_etf: bool) -> float:
        """比例報酬（不含最低手續費，回測統計用）：滑價＋手續費（買賣各一次）＋賣出證交稅。"""
        b, s = self.buy_px(buy), self.sell_px(sell)
        return s * (1 - self.fee_rate - self.tax_rate(is_etf)) / (b * (1 + self.fee_rate)) - 1


ZERO = Costs(fee_discount=0.0)  # 扣成本前（對照用）：不計手續費；稅另以 gross 旗標排除


def load() -> Costs:
    c = H.params("costs") or {}
    return Costs(**{k: float(v) for k, v in c.items() if k in Costs.__dataclass_fields__})


def gross_ret(buy: float, sell: float) -> float:
    return sell / buy - 1
