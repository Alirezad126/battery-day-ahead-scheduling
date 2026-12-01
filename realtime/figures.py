"""Figures for the real-time study, in the same style as the core figures."""

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.patches import FancyBboxPatch
from matplotlib.ticker import MaxNLocator, MultipleLocator

from realtime.intraday import run_day
from scheduler.plots import BLUE, GREEN, GREY, PURPLE, RED, THOUSANDS, save

HOURS = np.arange(1, 25)


def cumulative_gain(dailies, folder):
    """Extra value from real-time settlement, on top of the day-ahead strategy."""
    fig, ax = plt.subplots(figsize=(7.6, 3.4))
    for name, colour, style in [("Perfect real-time foresight", PURPLE, "-"),
                                ("Real-time re-planning", BLUE, "-"),
                                ("Re-planning on day-ahead prices only", GREY, "--")]:
        total = dailies[name]["gain"].cumsum()
        ax.plot(total.index, total, color=colour, ls=style, lw=1.9, label=name)
        ax.annotate(f"{total.iloc[-1]:+,.0f}", xy=(1.0, total.iloc[-1]),
                    xycoords=("axes fraction", "data"), xytext=(7, 0),
                    textcoords="offset points", va="center", fontsize=8.5,
                    color=colour, annotation_clip=False)
    ax.axhline(0, color="black", lw=0.9)
    ax.set(xlabel="Delivery date", ylabel="Cumulative gain (CAD)",
           title="Value added by real-time settlement over day-ahead only")
    ax.yaxis.set_major_formatter(THOUSANDS)
    ax.grid(True)
    ax.legend(loc="upper left")
    fig.tight_layout()
    save(fig, folder, "cumulative_gain")


def example_day(da_prices, rt_prices, battery, commitments, day, shrink, folder):
    """One day: the day-ahead commitment against what the battery actually did."""
    da = da_prices.loc[day].to_numpy(dtype=float)
    rt = rt_prices.loc[day].to_numpy(dtype=float)
    c_da, d_da, _, _ = commitments[day]
    previous = day - np.timedelta64(1, "D")
    last_gap = rt_prices.loc[previous, 24] - da_prices.loc[previous, 24]
    c, d = run_day(battery, da, rt, last_gap, shrink)

    fig, ax = plt.subplots(figsize=(7.6, 3.0))
    committed = ax.bar(HOURS - 0.2, d_da - c_da, 0.38, color=GREEN, ec="black", lw=0.45, zorder=3)
    actual = ax.bar(HOURS + 0.2, d - c, 0.38, color=BLUE, ec="black", lw=0.45, zorder=3)
    ax.axhline(0, color="black", lw=1.0, zorder=4)
    ax.set_ylim(-13, 13)
    ax.set_xlim(0.3, 24.7)
    ax.set_xticks(HOURS)
    ax.tick_params(axis="x", labelsize=7.5)
    ax.yaxis.set_major_locator(MultipleLocator(5))
    ax.grid(axis="y")
    ax.set(xlabel="Hour ending", ylabel="Net export (MWh)", title=f"{day:%-d %B %Y}")

    # Prices on a second axis, with its zero at the same height as energy zero.
    twin = ax.twinx()
    da_line, = twin.plot(HOURS, da, color="black", ls="--", lw=1.5, zorder=6)
    rt_line, = twin.plot(HOURS, rt, color=RED, lw=1.5, zorder=6)
    top = 1.14 * max(da.max(), rt.max())
    twin.set_ylim(-top, top)
    ticks = MaxNLocator(nbins=5, steps=[1, 2, 2.5, 5, 10]).tick_values(0, top)
    twin.set_yticks([t for t in ticks if 0 <= t <= top])
    twin.set_ylabel("Price (CAD/MWh)")

    fig.legend([committed, actual, da_line, rt_line],
               ["Day-ahead commitment", "Actual operation", "Day-ahead price", "Real-time price"],
               loc="lower center", ncol=4, columnspacing=1.3)
    fig.tight_layout(rect=(0, 0.1, 1, 1))
    save(fig, folder, "example_day")


def framework(folder):
    """Compact workflow of the real-time extension for one delivery day D."""
    fig, ax = plt.subplots(figsize=(7.2, 1.5))
    ax.set_xlim(0, 10)
    ax.set_ylim(-0.25, 1.95)
    ax.axis("off")

    def box(x, y, text, colour, w=1.55, h=0.8, lw=0.9, dashed=False):
        ax.add_patch(FancyBboxPatch((x - w / 2, y - h / 2), w, h,
                                    boxstyle="round,pad=0.02,rounding_size=0.08",
                                    facecolor=colour, edgecolor="#333333", linewidth=lw,
                                    linestyle="--" if dashed else "-"))
        if text:
            ax.text(x, y, text, ha="center", va="center", fontsize=8.4, linespacing=1.2)

    def arrow(start, end, bend=0.0):
        ax.annotate("", xy=end, xytext=start,
                    arrowprops=dict(arrowstyle="-|>", lw=1.0, color="#333333",
                                    shrinkA=0, shrinkB=0, connectionstyle=f"arc3,rad={bend}"))

    y = 0.85
    # Real-time optimizer: one container around the hourly loop
    box(5.0, 0.8, "", "#FAFAFA", w=5.9, h=2.0, lw=1.1, dashed=True)
    ax.text(5.0, 1.68, "Real-time optimizer, each hour $t$ of day $D$",
            ha="center", va="center", fontsize=8.6, weight="bold")
    box(0.85, y, "Day-ahead prices\n$p^{DA}$ (from $D-1$)", "#F4F4F4")
    box(3.05, y, r"Forecast RT prices" "\n" r"$p^{DA}_h + g\,\rho^{h-t+1}$", "#E3ECF6")
    box(5.0, y, "LP for hours $t..24$\nfrom current SOC", "#E2F0E3")
    box(6.95, y, "Carry out\nhour $t$ only", "#E2F0E3")
    # The commitment does not enter the optimizer, only the settlement.
    box(9.15, 1.5, "Day-ahead\ncommitment $q^{DA}$", "#E2F0E3", h=0.7)
    box(9.15, 0.45, "Settle $q-q^{DA}$\nat RT price", "#EEE6F3", h=0.7)
    arrow((1.63, y), (2.27, y))
    arrow((3.83, y), (4.22, y))
    arrow((5.78, y), (6.17, y))
    arrow((7.95, y), (8.37, 0.5))
    arrow((9.15, 1.15), (9.15, 0.8))
    # Loop back: observed RT price of hour t updates the gap. A shallow arc
    # that stays inside the container, with its label below it.
    arrow((6.95, y - 0.42), (3.05, y - 0.42), bend=-0.08)
    ax.text(5.0, -0.06, "RT price of hour $t$ observed, gap $g$ updated, $t \\to t+1$",
            ha="center", va="center", fontsize=7.6, style="italic", color="#444444")

    fig.tight_layout(pad=0.1)
    save(fig, folder, "framework_realtime")
