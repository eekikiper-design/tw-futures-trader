"""前視（look-ahead）品質 gate。

與 :mod:`tw_futures.quality_gate`（資料品質）互補：這裡檢查「訊號因果性」——
回測的進場/出場決策，是否引用了「決策當下尚不存在」的資料。

這是本專案四度踩到前視偏差後建立的固定關卡：
1. 趨勢 ensemble：Sharpe 2.13 → 0.48（訊號用了未來收盤）
2. 雙均線方向：t 4.31 → 0.79（用當日收盤分類當日）
3. 法人先行：同期 +0.45 vs 領先 +0.02（把同期當成領先）
4. 回踩短線：Sharpe 9.06 → 1.08（用完整時段找最低點再買）

核心原則：在時刻 t 的決策，只能用 `<= t`（或 `<= t-1`）的資料；
「完整時段的最小/最大」是「揭示後」資訊，不是當下可得的「滾動」資訊。
"""

from __future__ import annotations

import ast
import inspect
from dataclasses import dataclass, field
from typing import Any, Callable, List, Sequence


@dataclass
class LookaheadViolation:
    rule: str
    detail: str
    line: int | None = None
    severity: str = "error"  # "error"=確定前視（阻擋）；"warning"=需人工確認

    def __str__(self) -> str:
        loc = f" (line {self.line})" if self.line else ""
        return f"[{self.rule}] {self.detail}{loc}"


# --------------------------------------------------------------------------
# 靜態 lint：掃描程式碼，偵測常見前視模式
# --------------------------------------------------------------------------

class _Visitor(ast.NodeVisitor):
    def __init__(self) -> None:
        self.violations: List[LookaheadViolation] = []

    def visit_Call(self, node: ast.Call) -> None:
        # 1) shift(-N)：負 shift = 引用未來資料
        if isinstance(node.func, ast.Attribute) and node.func.attr == "shift":
            args = node.args
            if args:
                a = args[0]
                if isinstance(a, ast.UnaryOp) and isinstance(a.op, ast.USub):
                    self.violations.append(LookaheadViolation(
                        "NEGATIVE_SHIFT",
                        "shift(-N) 引用未來資料；訊號/標籤不得用負 shift",
                        node.lineno,
                    ))
                elif isinstance(a, ast.Constant) and isinstance(a.value, (int, float)) and a.value < 0:
                    self.violations.append(LookaheadViolation(
                        "NEGATIVE_SHIFT",
                        f"shift({a.value}) 引用未來資料",
                        node.lineno,
                    ))
        # 2) idxmin / idxmax：找極值「位置」＝ 揭示後資訊
        if isinstance(node.func, ast.Attribute) and node.func.attr in ("idxmin", "idxmax"):
            self.violations.append(LookaheadViolation(
                "IDX_EXTREMUM",
                f".{node.func.attr}() 回傳極值位置，通常是「用完整時段找最低/最高點」的前視",
                node.lineno,
            ))
        # 3) rolling(N).min/max 未 shift(1)：可能是「訊號在收盤、進場在隔日」的合法寫法，
        #    也可能是「買在窗口最低點」的前視 → 標為「警告」，需人工確認
        if (
            isinstance(node.func, ast.Attribute)
            and node.func.attr in ("min", "max")
            and isinstance(node.func.value, ast.Call)
            and isinstance(node.func.value.func, ast.Attribute)
            and node.func.value.func.attr == "rolling"
        ):
            self.violations.append(LookaheadViolation(
                "WINDOWED_EXTREMUM",
                "rolling(N).min()/.max() 含當下 bar 極值；若用於「進場價」是前視，"
                "若用於「收盤後的訊號」（隔日進場）則合法，請人工確認",
                node.lineno,
                severity="warning",
            ))
        self.generic_visit(node)


def scan_source(source: str) -> List[LookaheadViolation]:
    """掃描程式碼字串，回傳前視違規清單。"""
    tree = ast.parse(source)
    v = _Visitor()
    v.visit(tree)
    return v.violations


def scan_callable(fn: Callable) -> List[LookaheadViolation]:
    """掃描函數的原始碼（若有原始碼）。"""
    try:
        src = inspect.getsource(fn)
    except (OSError, TypeError):
        return []
    return scan_source(src)


# --------------------------------------------------------------------------
# 執行期 harness：因果 map，結構上杜絕前視
# --------------------------------------------------------------------------

def causal_map(fn: Callable[[Sequence[Any]], Any], bars: Sequence[Any]) -> List[Any]:
    """逐根餵給 ``fn``，只傳 ``bars[:i+1]``（含當下，不含未來）。

    若 ``fn`` 企圖索引未來元素，會拿到 IndexError 或空值——這是「結構上」的前視防護。
    用它當「金標準」：把向量化回測的結果與 causal_map 對照，差異即為前視。
    """
    out: List[Any] = []
    for i in range(len(bars)):
        out.append(fn(bars[: i + 1]))
    return out


# --------------------------------------------------------------------------
# 人類檢查清單（每次回測接受前逐項勾）
# --------------------------------------------------------------------------

CHECKLIST: List[str] = [
    "1. 時刻 t 的訊號，只用 <= t（日線收盤訊號用 <= t-1）的資料？",
    "2. 有沒有用「完整時段」的 min/max/idxmin 來訂進場價？（= 前視）",
    "3. 有沒有 shift(-N)（未來資料）出現在訊號或標籤？",
    "4. 分類/標籤是否用了「當日收盤」來解釋「當日報酬」？（循環論證）",
    "5. 法人/籌碼等「盤後才公布」的資料，訊號是否 shift 1 天才用？",
    "6. 參數（beta/均線/std）是否只用「訓練窗口」，未用全樣本？",
    "7. 有無做「revealed vs causal」對照（scan_source + causal_map）？",
]


def checklist() -> List[str]:
    return list(CHECKLIST)


# --------------------------------------------------------------------------
# 高層 gate：對策略函數執行全套前視檢查
# --------------------------------------------------------------------------

@dataclass
class LookaheadReport:
    violations: List[LookaheadViolation] = field(default_factory=list)

    @property
    def errors(self) -> List[LookaheadViolation]:
        return [v for v in self.violations if v.severity == "error"]

    @property
    def warnings(self) -> List[LookaheadViolation]:
        return [v for v in self.violations if v.severity == "warning"]

    @property
    def passed(self) -> bool:
        """只有「確定前視」（error）會阻擋；warning 不阻擋。"""
        return not self.errors


def check(fn_or_source: Any) -> LookaheadReport:
    """對一個函數或程式碼字串執行前視 gate。

    用法：
        report = lookahead_gate.check(my_strategy_function)
        if not report.passed:
            raise LookaheadGateError(str(report))
    """
    if isinstance(fn_or_source, str):
        violations = scan_source(fn_or_source)
    elif callable(fn_or_source):
        violations = scan_callable(fn_or_source)
    else:
        raise TypeError("lookahead_gate.check 需要函數或程式碼字串")
    return LookaheadReport(violations=violations)


class LookaheadGateError(RuntimeError):
    pass
