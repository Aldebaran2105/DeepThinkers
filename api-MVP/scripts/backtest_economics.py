"""Run a fully synthetic economics backtest; no production or competition data used."""
from app.modules.optimization.service import optimize_staffing


def scenarios() -> list[dict]:
    common = {"horizon_minutes": 60, "units_per_staff": 10, "budget": 40,
              "value_per_served_unit": 5, "currency": "PEN"}
    return [
        {**common, "branches": [
            {"id": "north", "available_staff": 4, "min_staff": 2, "demand": 20, "capacity": 40},
            {"id": "south", "available_staff": 1, "min_staff": 1, "demand": 35, "capacity": 40}],
         "transfers": [{"origin": "north", "target": "south", "max_staff": 2,
                        "travel_minutes": 25, "cost": 20}]},
        # Explicitly infeasible: mandatory served demand cannot be met by available capacity.
        {**common, "minimum_total_served": 100, "branches": [
            {"id": "isolated", "available_staff": 1, "min_staff": 1, "demand": 100, "capacity": 10}],
         "transfers": []},
    ]


def main() -> None:
    for index, scenario in enumerate(scenarios(), start=1):
        print({"case": index, **optimize_staffing(scenario)})


if __name__ == "__main__":
    main()
