"""The four figures used in the report and the slides, in one style."""

from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.patches import FancyBboxPatch
from matplotlib.ticker import FuncFormatter, MaxNLocator, MultipleLocator

HOURS = np.arange(1, 25)
GREEN, PURPLE, BLUE, RED = "#2E7D32", "#6A3D9A", "#1F6FB4", "#E35A4C"
GREY, ORANGE = "#8C8C8C", "#E08A1E"
THOUSANDS = FuncFormatter(lambda x, _: f"{x:,.0f}")

plt.rcParams.update({
    "font.family": "serif",
    "font.serif": ["Times New Roman", "Times", "DejaVu Serif"],
    "mathtext.fontset": "stix",
    "font.size": 9.5, "axes.titlesize": 10.5, "axes.labelsize": 10,
    "xtick.labelsize": 8.5, "ytick.labelsize": 8.5, "legend.fontsize": 8.5,
    "axes.linewidth": 0.8, "axes.axisbelow": True,
    "grid.color": "#B0B0B0", "grid.linestyle": ":", "grid.linewidth": 0.6,
    "legend.edgecolor": "#444444", "legend.framealpha": 1.0,
    "savefig.dpi": 320, "savefig.bbox": "tight", "savefig.pad_inches": 0.06,
})


def save(fig, folder, name):
    """Write PNG for slides and PDF for the report."""
    for ext in ("png", "pdf"):
        fig.savefig(Path(folder) / f"{name}.{ext}")
    plt.close(fig)


def framework(folder):
    """Workflow for one delivery day D, aligned with when each step happens."""
    fig, ax = plt.subplots(figsize=(7.2, 2.0))
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 3.75)
    ax.axis("off")

    def box(x, y, text, colour, w=1.62, h=0.95):
        ax.add_patch(FancyBboxPatch((x - w / 2, y - h / 2), w, h,
                                    boxstyle="round,pad=0.02,rounding_size=0.08",
                                    facecolor=colour, edgecolor="#333333", linewidth=0.9))
        ax.text(x, y, text, ha="center", va="center", fontsize=8.6, linespacing=1.25)

    def arrow(start, end, dashed=False, bend=0.0):
        ax.annotate("", xy=end, xytext=start,
                    arrowprops=dict(arrowstyle="-|>", lw=1.0, color="#333333",
                                    linestyle="--" if dashed else "-", shrinkA=0, shrinkB=0,
                                    connectionstyle=f"arc3,rad={bend}"))

    # Timeline
    ax.plot([0.25, 9.75], [3.1, 3.1], color="#777777", lw=0.9)
    for x, label in [(0.95, "$D-2$\nlast published prices"),
                     (4.75, "$D-1$ morning\nschedule submitted"),
                     (8.55, "$D$\ndelivery and settlement")]:
        ax.plot([x, x], [3.01, 3.19], color="#555555", lw=1.0)
        ax.text(x, 3.26, label, ha="center", va="bottom", fontsize=8.2, linespacing=1.15)

    # Pipeline
    y = 2.05
    box(0.95, y, "Price history\ndays up to $D-2$", "#F4F4F4")
    box(2.85, y, "Forecast $\\hat{p}$\nsimilar-day median", "#E3ECF6")
    box(4.75, y, "Daily LP (1)\nPyomo + HiGHS", "#E2F0E3")
    box(6.65, y, "Fixed schedule\n$c_h$, $d_h$", "#E2F0E3")
    box(8.55, y, "Settlement\nat actual prices $p$", "#EEE6F3")
    for x in (0.95, 2.85, 4.75, 6.65):
        arrow((x + 0.81, y), (x + 1.09, y))

    # Actual prices are used for settlement, and by perfect foresight only
    box(6.65, 0.5, "Actual prices $p$\npublished for day $D$", "#F4F4F4", w=1.9, h=0.78)
    arrow((7.6, 0.5), (8.55, y - 0.475), bend=0.25)
    arrow((5.7, 0.5), (4.75, y - 0.475), dashed=True, bend=-0.25)
    ax.text(4.6, 0.75, "perfect foresight\nbenchmark only", ha="right", va="center",
            fontsize=7.6, style="italic", color="#444444", linespacing=1.15)

    fig.tight_layout(pad=0.2)
    save(fig, folder, "framework")


def cumulative_value(dailies, folder):
    """Cumulative value of the strategy against both benchmarks."""
    fig, ax = plt.subplots(figsize=(7.6, 3.5))
    for name, colour, style in [("Perfect foresight", PURPLE, "-"),
                                ("Similar-day median", GREEN, "-"),
                                ("Two-hour rule", GREY, "--")]:
        total = dailies[name]["value"].cumsum()
        ax.plot(total.index, total, color=colour, ls=style, lw=1.9, label=name)
        # Final value written just outside the right edge of the plot.
        ax.annotate(f"{total.iloc[-1]:,.0f}", xy=(1.0, total.iloc[-1]),
                    xycoords=("axes fraction", "data"), xytext=(7, 0),
                    textcoords="offset points", va="center", fontsize=8.5,
                    color=colour, annotation_clip=False)
    ax.set(xlabel="Delivery date", ylabel="Cumulative value (CAD)",
           title="Cumulative settled value over the backtest window")
    ax.yaxis.set_major_formatter(THOUSANDS)
    ax.grid(True)
    ax.legend(loc="lower right")
    fig.tight_layout()
    save(fig, folder, "cumulative_value")


def sensitivity(table, folder):
    """Value, capture rate and cycling against the degradation cost."""
    fig, axes = plt.subplots(1, 3, figsize=(9.8, 3.1))
    k = table.index
    axes[0].plot(k, table["foresight_cad"], color=PURPLE, marker="s", lw=1.8, label="Perfect foresight")
    axes[0].plot(k, table["strategy_cad"], color=GREEN, marker="o", lw=1.8, label="Strategy")
    axes[0].set(ylabel="Total value (CAD)", title="(a) Value", ylim=(0, None))
    axes[0].yaxis.set_major_formatter(THOUSANDS)
    axes[0].legend(loc="lower left")
    axes[1].plot(k, table["capture_pct"], color=RED, marker="o", lw=1.8)
    axes[1].set(ylabel="Capture rate (%)", title="(b) Share of perfect foresight")
    axes[2].plot(k, table["cycles_per_day"], color=BLUE, marker="o", lw=1.8)
    axes[2].set(ylabel="Cycles per day", title="(c) Battery use")
    for ax in axes:
        ax.axvline(15, color="#555555", ls="--", lw=0.9)
        ax.set_xlabel("Degradation cost (CAD/MWh)")
        ax.grid(True)
    fig.tight_layout()
    save(fig, folder, "sensitivity")


def day_comparison(prices, days, strategy, foresight, folder):
    """Two days, with the strategy and perfect-foresight schedules side by side.

    strategy and foresight are (daily table, schedules) as returned by run_backtest.
    """
    # Drawn at the report's text width (about 7 in) so fonts print at true size.
    fig, axes = plt.subplots(1, len(days), figsize=(7.0, 2.15))
    for ax, day, tag in zip(axes, days, "abcd"):
        c_s, d_s, soc_s, predicted = strategy[1][day]
        c_f, d_f, soc_f, _ = foresight[1][day]
        actual = prices.loc[day].to_numpy(dtype=float)

        # Energy at the grid connection: discharge positive, charge negative.
        bar_s = ax.bar(HOURS - 0.2, d_s - c_s, 0.4, color=GREEN, ec="black", lw=0.4, zorder=3)
        bar_f = ax.bar(HOURS + 0.2, d_f - c_f, 0.4, color=PURPLE, ec="black", lw=0.4, zorder=3)
        soc_line_s, = ax.plot(HOURS, soc_s, color=BLUE, lw=1.1, zorder=5)
        soc_line_f, = ax.plot(HOURS, soc_f, color=BLUE, lw=1.1, ls=(0, (4, 2)), alpha=0.75, zorder=5)
        ax.axhline(0, color="black", lw=1.0, zorder=4)
        up = max(d_s.max(), d_f.max(), soc_s.max(), soc_f.max())
        down = max(c_s.max(), c_f.max(), 1.0)
        ax.set_ylim(-1.30 * down, 1.14 * up)
        ax.set_xlim(0.3, 24.7)
        ax.set_xticks(HOURS[1::2])   # every second hour keeps the axis readable
        ax.tick_params(labelsize=8)
        ax.yaxis.set_major_locator(MultipleLocator(10))
        ax.grid(axis="y")
        ax.set_xlabel("Hour ending", fontsize=9, labelpad=2)
        ax.set_ylabel("Energy (MWh)", fontsize=9, labelpad=2)
        ax.set_title(f"({tag}) {day:%-d %B %Y}: strategy {strategy[0].loc[day, 'value']:+,.0f}, "
                     f"foresight {foresight[0].loc[day, 'value']:+,.0f} CAD", fontsize=9, pad=4)

        # Prices on a second axis, with its zero at the same height as energy zero.
        twin = ax.twinx()
        price_actual, = twin.plot(HOURS, actual, color="black", ls="--", lw=1.5, zorder=6)
        price_forecast, = twin.plot(HOURS, predicted, color=ORANGE, ls=":", lw=1.4, zorder=6)
        top = 1.14 * max(actual.max(), predicted.max())
        low, high = ax.get_ylim()
        zero = -low / (high - low)
        twin.set_ylim(-zero * top / (1 - zero), top)
        ticks = MaxNLocator(nbins=5, steps=[1, 2, 2.5, 5, 10]).tick_values(0, top)
        twin.set_yticks([t for t in ticks if 0 <= t <= top])
        twin.tick_params(labelsize=8)
        twin.set_ylabel("Price (CAD/MWh)", fontsize=9, labelpad=3)

    # One legend row under both panels.
    fig.legend([bar_s, bar_f, soc_line_s, soc_line_f, price_actual, price_forecast],
               ["Strategy", "Perfect foresight", "State of charge, strategy",
                "State of charge, foresight", "Price, actual", "Price, forecast"],
               loc="lower center", ncol=6, fontsize=7.6, columnspacing=1.0,
               handlelength=1.6, handletextpad=0.4, borderpad=0.35, frameon=False)
    fig.tight_layout(rect=(0, 0.085, 1, 1), w_pad=1.2, h_pad=0.2)
    save(fig, folder, "day_comparison")
