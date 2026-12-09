"""資料異常防護：每個來源抓完都要過檢查，失敗即標記，不發建議。"""
from __future__ import annotations
from dataclasses import dataclass, field


@dataclass
class Rule:
    min_rows: int = 1
    required: tuple[str, ...] = ()
    # 欄位 -> (下限, 上限)；超出視為異常
    ranges: dict[str, tuple[float, float]] = field(default_factory=dict)
    # 與上次筆數比，變動超過此比例視為異常（0 = 不檢查）
    max_row_change: float = 0.5


def to_num(v) -> float | None:
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).replace(",", "").replace("+", "").replace("%", "").strip()
    if s in ("", "-", "--", "N/A", "X"):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def check(rows: list[dict], rule: Rule, prev_rows: int | None = None) -> list[str]:
    """回傳問題清單；空清單 = 通過。"""
    issues: list[str] = []
    n = len(rows)
    if n < rule.min_rows:
        issues.append(f"筆數 {n} < 下限 {rule.min_rows}")
        return issues
    for col in rule.required:
        miss = sum(1 for r in rows if r.get(col) in (None, ""))
        if miss:
            issues.append(f"欄位「{col}」缺 {miss} 筆")
    for col, (lo, hi) in rule.ranges.items():
        bad = [r.get(col) for r in rows if (x := to_num(r.get(col))) is not None and not lo <= x <= hi]
        if bad:
            issues.append(f"欄位「{col}」{len(bad)} 筆超出 [{lo},{hi}]，例 {bad[0]}")
    if rule.max_row_change and prev_rows:
        chg = abs(n - prev_rows) / prev_rows
        if chg > rule.max_row_change:
            issues.append(f"筆數 {n} 與上次 {prev_rows} 相差 {chg:.0%}")
    return issues
