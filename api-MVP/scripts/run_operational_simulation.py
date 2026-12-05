"""Start MOCK continuous simulation; business hours default to 09:00-17:00 UTC."""

import argparse

from app.modules.simulation.service import run


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--interval", type=float, default=5)
    parser.add_argument("--hours", type=float, default=1)
    parser.add_argument("--seed", type=int, default=2026)
    parser.add_argument("--scenario", choices=("steady", "surge", "sensor_outage"), default="steady")
    parser.add_argument("--historical-ticks", type=int, default=30,
                        help="synthetic warm-up events before live ticks")
    parser.add_argument("--arrival-profile", action="append", default=[], metavar="BRANCH=PROB",
                        help="branch arrival probability override; repeatable (env: SIM_BRANCH_ARRIVAL_PROFILES JSON)")
    parser.add_argument("--business-open", help="local opening time HH:MM (env: SIM_BUSINESS_OPEN)")
    parser.add_argument("--business-close", help="local closing time HH:MM (env: SIM_BUSINESS_CLOSE)")
    parser.add_argument("--business-timezone", help="IANA timezone, default UTC (env: SIM_BUSINESS_TIMEZONE)")
    parser.add_argument("--wavetec-waiting-error-sd", type=float,
                        help="Wavetec waiting measurement noise SD (env: SIM_WAVETEC_WAITING_ERROR_SD)")
    parser.add_argument("--wavetec-serving-error-sd", type=float,
                        help="Wavetec serving measurement noise SD (env: SIM_WAVETEC_SERVING_ERROR_SD)")
    args = parser.parse_args()
    profiles = {}
    for item in args.arrival_profile:
        try:
            code, value = item.split("=", 1)
            profiles[code] = float(value)
        except ValueError:
            parser.error(f"invalid --arrival-profile {item!r}; expected BRANCH=PROB")
    run(interval=args.interval, hours=args.hours, seed=args.seed,
        scenario=args.scenario, historical_ticks=args.historical_ticks,
        arrival_profiles=profiles or None, business_open=args.business_open,
        business_close=args.business_close, business_timezone=args.business_timezone,
        wavetec_waiting_error_sd=args.wavetec_waiting_error_sd,
        wavetec_serving_error_sd=args.wavetec_serving_error_sd)


if __name__ == "__main__":
    main()
