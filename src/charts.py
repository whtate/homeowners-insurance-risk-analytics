"""Matplotlib chart helpers (consistent style; used by notebooks and the report generator).

Palette: validated reference categorical slots 1-2 (blue #257de0, orange #f47230); text in ink
tokens, recessive gridlines, one y-axis per chart (small multiples instead of dual axes).
"""
from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import matplotlib.ticker as mtick  # noqa: E402
import pandas as pd  # noqa: E402

BLUE, ORANGE = "#257de0", "#f47230"
INK, INK2, GRID, AXIS = "#191919", "#666666", "#e7e7e7", "#c2c2c2"
NOTE = "Synthetic data - illustrative only"

plt.rcParams.update({
    "figure.dpi": 110, "savefig.dpi": 150, "font.size": 10, "axes.edgecolor": AXIS, "axes.labelcolor": INK2,
    "axes.titlecolor": INK, "axes.titlesize": 12, "axes.titleweight": "bold", "axes.titlelocation": "left",
    "xtick.color": INK2, "ytick.color": INK2, "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.8,
    "axes.spines.top": False, "axes.spines.right": False, "legend.frameon": False, "legend.labelcolor": INK2,
    "axes.axisbelow": True,
})


def _finish(fig, path: Path | None, note: str = NOTE):
    fig.text(0.01, 0.005, note, fontsize=8, color=INK2)
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    if path:
        path.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(path, bbox_inches="tight", facecolor="white")
    return fig


def loss_ratio_by_state(state: pd.DataFrame, portfolio_lr: float, path: Path | None = None):
    """Horizontal stacked bars: non-cat + cat loss ratio per state, with portfolio reference line."""
    d = state.assign(noncat=lambda x: (x.incurred_loss - x.cat_incurred_loss) / x.earned_premium,
                     cat=lambda x: x.cat_incurred_loss / x.earned_premium).sort_values("loss_ratio")
    fig, ax = plt.subplots(figsize=(8, 4.6))
    ax.barh(d.state, d.noncat, color=BLUE, height=0.62, label="Non-catastrophe", edgecolor="white", linewidth=2)
    ax.barh(d.state, d.cat, left=d.noncat, color=ORANGE, height=0.62, label="Catastrophe", edgecolor="white", linewidth=2)
    for y, v in zip(d.state, d.loss_ratio):
        ax.text(v + 0.015, y, f"{v:.0%}", va="center", color=INK, fontsize=9)
    ax.axvline(portfolio_lr, color=INK2, linestyle="--", linewidth=1)
    ax.text(portfolio_lr, -0.75, f" Portfolio {portfolio_lr:.1%}", color=INK2, fontsize=8, va="bottom")
    ax.xaxis.set_major_formatter(mtick.PercentFormatter(1.0))
    ax.grid(axis="y", visible=False)
    ax.set_title("Loss ratio by state, Jan 2024 - Dec 2025 (incurred / earned premium)")
    ax.set_xlabel("Loss ratio")
    ax.legend(loc="lower right")
    return _finish(fig, path)


def monthly_frequency_severity(monthly: pd.DataFrame, path: Path | None = None, immature_months: int = 2):
    """Two small multiples sharing the x-axis: frequency per 100 house-years and severity."""
    m = monthly.sort_values("month")
    fig, axes = plt.subplots(2, 1, figsize=(9, 5.6), sharex=True)
    for ax, col, scale, title, fmt in (
        (axes[0], "claim_frequency", 100, "Claim frequency (claims per 100 earned house-years)", "{x:.0f}"),
        (axes[1], "claim_severity", 1, "Claim severity (incurred loss per claim, USD)", "${x:,.0f}"),
    ):
        ax.plot(m.month, m[col] * scale, color=BLUE, linewidth=2, marker="o", markersize=4)
        ax.set_title(title, fontsize=11)
        ax.yaxis.set_major_formatter(mtick.StrMethodFormatter(fmt))
        cut = m.month.iloc[-immature_months]
        ax.axvspan(cut - pd.Timedelta(days=15), m.month.iloc[-1] + pd.Timedelta(days=15), color=GRID, alpha=0.7, linewidth=0)
    axes[0].text(m.month.iloc[-immature_months], axes[0].get_ylim()[1] * 0.92, " immature", color=INK2, fontsize=8)
    return _finish(fig, path, NOTE + ". Shaded months: claims still being reported (valuation 2025-12-31).")


def characteristic_bars(df: pd.DataFrame, label_col: str, title: str, path: Path | None = None, metric: str = "loss_ratio"):
    fig, ax = plt.subplots(figsize=(7, 3.8))
    ax.bar(df[label_col].astype(str), df[metric], color=BLUE, width=0.6, edgecolor="white", linewidth=2)
    for x, v, n in zip(df[label_col].astype(str), df[metric], df["claim_count"]):
        ax.text(x, v + 0.01, f"{v:.0%}\n({int(n):,} claims)", ha="center", va="bottom", fontsize=8, color=INK)
    ax.yaxis.set_major_formatter(mtick.PercentFormatter(1.0))
    ax.set_ylim(0, df[metric].max() * 1.25)
    ax.grid(axis="x", visible=False)
    ax.set_title(title)
    return _finish(fig, path)


def growth_vs_loss_ratio(scorecard: pd.DataFrame, portfolio_lr: float, portfolio_growth: float, path: Path | None = None):
    """Scatter of written premium growth vs loss ratio with portfolio reference lines."""
    fig, ax = plt.subplots(figsize=(7.5, 5))
    ax.scatter(scorecard.written_premium_growth_yoy, scorecard.loss_ratio, s=70, color=BLUE, edgecolor="white", linewidth=2, zorder=3)
    for _, r in scorecard.iterrows():
        ax.annotate(r.state, (r.written_premium_growth_yoy, r.loss_ratio), xytext=(6, 4), textcoords="offset points", color=INK, fontsize=9)
    ax.axhline(portfolio_lr, color=INK2, linestyle="--", linewidth=1)
    ax.axvline(portfolio_growth, color=INK2, linestyle="--", linewidth=1)
    ax.text(ax.get_xlim()[1], portfolio_lr, "portfolio LR ", ha="right", va="bottom", color=INK2, fontsize=8)
    ax.text(portfolio_growth, ax.get_ylim()[0], " portfolio growth", va="bottom", color=INK2, fontsize=8)
    ax.xaxis.set_major_formatter(mtick.PercentFormatter(1.0))
    ax.yaxis.set_major_formatter(mtick.PercentFormatter(1.0))
    ax.set_xlabel("Written premium growth, 2025 vs 2024")
    ax.set_ylabel("Loss ratio, Jan 2024 - Dec 2025")
    ax.set_title("Growth vs. loss ratio by state (lower right = faster growth, lower loss ratio)")
    return _finish(fig, path)


def pricing_scenarios(static: pd.DataFrame, elastic: pd.DataFrame, path: Path | None = None):
    """Two panels: modeled loss ratio by scenario, and modeled earned premium static vs elasticity."""
    fig, axes = plt.subplots(1, 2, figsize=(10, 4))
    x = range(len(static))
    axes[0].bar(x, static.modeled_loss_ratio, color=BLUE, width=0.6, edgecolor="white", linewidth=2)
    for i, v in zip(x, static.modeled_loss_ratio):
        axes[0].text(i, v + 0.01, f"{v:.1%}", ha="center", fontsize=9, color=INK)
    axes[0].set_xticks(list(x), static.name, rotation=20)
    axes[0].yaxis.set_major_formatter(mtick.PercentFormatter(1.0))
    axes[0].set_ylim(0, static.modeled_loss_ratio.max() * 1.2)
    axes[0].grid(axis="x", visible=False)
    axes[0].set_title("Modeled 2025 loss ratio (losses held constant)", fontsize=11)
    w = 0.38
    axes[1].bar([i - w / 2 for i in x], static.premium_change_vs_base, w, color=BLUE, label="Static (no customer response)",
                edgecolor="white", linewidth=2)
    axes[1].bar([i + w / 2 for i in x], elastic.premium_change_vs_base, w, color=ORANGE, label="Illustrative elasticity",
                edgecolor="white", linewidth=2)
    axes[1].axhline(0, color=AXIS, linewidth=1)
    axes[1].set_xticks(list(x), static.name, rotation=20)
    axes[1].yaxis.set_major_formatter(mtick.PercentFormatter(1.0))
    axes[1].grid(axis="x", visible=False)
    axes[1].set_title("Change in modeled 2025 earned premium vs current", fontsize=11)
    axes[1].legend(loc="upper left", fontsize=8)
    return _finish(fig, path, NOTE + ". Simplified scenarios, not an actuarial rate indication.")
