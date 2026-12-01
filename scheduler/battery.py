"""The battery: its parameters, the daily scheduling LP and the settlement formula."""

import math
from dataclasses import dataclass

import numpy as np
import pyomo.environ as pyo

HOURS = range(1, 25)
SOLVER = pyo.SolverFactory("appsi_highs")


@dataclass(frozen=True)
class Battery:
    """A battery, with the brief's values as defaults.

    A different battery is one line, for example Battery(capacity_mwh=40)
    or Battery(degradation_cost=25).
    """

    power_mw: float = 10.0
    capacity_mwh: float = 20.0
    soc_start_mwh: float = 10.0          # required at the start and the end of every day
    round_trip_efficiency: float = 0.85
    degradation_cost: float = 15.0       # CAD per MWh discharged

    @property
    def eta(self):
        """One-way efficiency. The round trip is split evenly between charging and discharging."""
        return math.sqrt(self.round_trip_efficiency)

    def schedule(self, prices, charge_hours=None, discharge_hours=None):
        """Best schedule for one day against 24 prices.

        Returns charge, discharge and state of charge, each 24 values in MWh,
        measured at the grid connection. charge_hours and discharge_hours limit
        trading to a set of hours (used by the two-hour rule).

        No binary variables: charging and discharging in the same hour only pays
        at negative prices, which main.py checks never occur.
        """
        def limit(allowed):
            return lambda m, h: (0.0, self.power_mw if allowed is None or h in allowed else 0.0)

        m = pyo.ConcreteModel()
        m.H = pyo.Set(initialize=list(HOURS), ordered=True)
        m.charge = pyo.Var(m.H, bounds=limit(charge_hours))
        m.discharge = pyo.Var(m.H, bounds=limit(discharge_hours))
        m.soc = pyo.Var(m.H, bounds=(0.0, self.capacity_mwh))

        def energy_balance(m, h):
            previous = self.soc_start_mwh if h == 1 else m.soc[h - 1]
            return m.soc[h] == previous + self.eta * m.charge[h] - m.discharge[h] / self.eta

        m.energy_balance = pyo.Constraint(m.H, rule=energy_balance)
        m.end_of_day = pyo.Constraint(expr=m.soc[24] == self.soc_start_mwh)
        m.value = pyo.Objective(
            expr=sum(prices[h - 1] * (m.discharge[h] - m.charge[h])
                     - self.degradation_cost * m.discharge[h] for h in m.H),
            sense=pyo.maximize,
        )

        status = str(SOLVER.solve(m).solver.termination_condition).lower()
        if "optimal" not in status:
            raise RuntimeError(f"solver did not reach optimality: {status}")

        # Clip tiny solver noise such as -1e-16.
        charge = np.clip([pyo.value(m.charge[h]) for h in HOURS], 0.0, None)
        discharge = np.clip([pyo.value(m.discharge[h]) for h in HOURS], 0.0, None)
        soc = np.clip([pyo.value(m.soc[h]) for h in HOURS], 0.0, None)
        return charge, discharge, soc

    def settle(self, charge, discharge, prices):
        """Value of a schedule at the given prices: sum p(d - c) - k sum d."""
        traded = float(np.dot(prices, discharge - charge))
        return traded - self.degradation_cost * float(discharge.sum())
