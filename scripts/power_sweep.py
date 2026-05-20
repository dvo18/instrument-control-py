"""
scripts/power_sweep.py
-----------------------
Automated power sweep measurement.

Sweeps the output power of a signal generator over a defined range and
records what the spectrum analyzer measures at each step. This is a
standard RF verification procedure used in automated test systems.

Common applications:
  - Verify transmitter power control range
  - Calibrate the gain flatness of an amplifier
  - Check receiver linearity

The structure of this script mirrors a typical NI TestStand sequence:
  Initialize → Configure → Measure loop → Report → Cleanup

Output: CSV report saved to ../reports/power_sweep_<timestamp>.csv
"""

import sys
import os
import csv
import time
import logging
from datetime import datetime

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from src.instruments import SignalGenerator, SpectrumAnalyzer
from src.mock_server import SCPIServer, DEFAULT_STATE

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s"
)
logger = logging.getLogger(__name__)


# ─────────────────────────────────────────────────────────────────────────────
# Test parameters
# In a real NI TestStand sequence these would be Station Globals or loaded
# from an external configuration file.
# ─────────────────────────────────────────────────────────────────────────────
TEST_CONFIG = {
    "host":                  "127.0.0.1",
    "sg_port":               5025,        # Signal Generator port
    "sa_port":               5026,        # Spectrum Analyzer port
    "carrier_freq_hz":       1e9,         # 1 GHz carrier
    "power_start_dbm":       -30.0,
    "power_stop_dbm":        0.0,
    "power_step_dbm":        5.0,
    "settling_time_s":       0.05,        # instrument settling time after power change
    "measurements_per_step": 3,           # average N readings to reduce noise
    "max_error_dbm":         0.5,         # pass/fail limit ±0.5 dBm
}


def run_power_sweep() -> list[dict]:
    """
    Execute the power sweep and return a list of result records.

    Each record contains:
      set_power_dbm      — commanded power
      measured_power_dbm — analyzer reading (averaged)
      error_dbm          — difference (measured - set)
      pass_fail          — "PASS" or "FAIL" against max_error_dbm limit
    """
    results = []

    power = TEST_CONFIG["power_start_dbm"]
    setpoints = []
    while power <= TEST_CONFIG["power_stop_dbm"] + 1e-9:
        setpoints.append(round(power, 1))
        power += TEST_CONFIG["power_step_dbm"]

    logger.info(f"Starting power sweep: {setpoints[0]} to {setpoints[-1]} dBm "
                f"in {TEST_CONFIG['power_step_dbm']} dBm steps")
    logger.info(f"Carrier frequency: {TEST_CONFIG['carrier_freq_hz']/1e9:.3f} GHz")

    # Using context managers guarantees close() is called even on exceptions.
    with SignalGenerator(TEST_CONFIG["host"], TEST_CONFIG["sg_port"]) as sg, \
         SpectrumAnalyzer(TEST_CONFIG["host"], TEST_CONFIG["sa_port"]) as sa:

        # ── Initialise instruments to known state ─────────────────────────────
        logger.info("Resetting instruments to known state...")
        sg.reset()
        sa.reset()
        sg.clear()
        sa.clear()

        # ── Configure ─────────────────────────────────────────────────────────
        sa.configure(
            center_freq_hz=TEST_CONFIG["carrier_freq_hz"],
            span_hz=10e6
        )
        sa.set_rbw(1e6)
        sg.set_frequency(TEST_CONFIG["carrier_freq_hz"])
        sg.enable_output()

        # ── Measurement loop ──────────────────────────────────────────────────
        logger.info("─" * 55)
        logger.info(f"{'Set (dBm)':>12} {'Meas (dBm)':>12} {'Error (dB)':>12} {'Result':>8}")
        logger.info("─" * 55)

        for set_power in setpoints:
            sg.set_power(set_power)
            # Wait for instrument to settle at new power level
            time.sleep(TEST_CONFIG["settling_time_s"])

            # Average multiple readings to reduce measurement noise.
            # Averaging N samples reduces noise by √N (central limit theorem).
            readings = [
                sa.measure_power()
                for _ in range(TEST_CONFIG["measurements_per_step"])
            ]
            measured = sum(readings) / len(readings)
            error = measured - set_power
            passed = abs(error) <= TEST_CONFIG["max_error_dbm"]

            record = {
                "set_power_dbm":      set_power,
                "measured_power_dbm": round(measured, 3),
                "error_dbm":          round(error, 3),
                "pass_fail":          "PASS" if passed else "FAIL",
            }
            results.append(record)

            status_icon = "✓" if passed else "✗"
            logger.info(
                f"{set_power:>12.1f} {measured:>12.3f} {error:>+12.3f} "
                f"{status_icon} {record['pass_fail']:>6}"
            )

        # ── Safe shutdown ─────────────────────────────────────────────────────
        sg.disable_output()
        logger.info("─" * 55)

    return results


def save_report(results: list[dict]) -> str:
    """Save results to a CSV file with timestamp."""
    os.makedirs("reports", exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"reports/power_sweep_{timestamp}.csv"

    fieldnames = ["set_power_dbm", "measured_power_dbm", "error_dbm", "pass_fail"]
    with open(filename, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(results)

    return filename


def print_summary(results: list[dict]) -> None:
    total = len(results)
    passed = sum(1 for r in results if r["pass_fail"] == "PASS")
    failed = total - passed
    max_err = max(abs(r["error_dbm"]) for r in results)

    logger.info("")
    logger.info("═" * 40)
    logger.info("TEST SUMMARY")
    logger.info("═" * 40)
    logger.info(f"  Total steps : {total}")
    logger.info(f"  PASS        : {passed}")
    logger.info(f"  FAIL        : {failed}")
    logger.info(f"  Max error   : {max_err:.3f} dB")
    logger.info(f"  Limit       : ±{TEST_CONFIG['max_error_dbm']:.1f} dB")
    logger.info(f"  Overall     : {'PASS' if failed == 0 else 'FAIL'}")
    logger.info("═" * 40)


if __name__ == "__main__":
    shared_state = dict(DEFAULT_STATE)
    shared_state["errors"] = []

    sg_server = SCPIServer(port=5025, shared_state=shared_state)
    sa_server = SCPIServer(port=5026, shared_state=shared_state)
    sg_server.start()
    sa_server.start()
    time.sleep(0.2)

    try:
        results = run_power_sweep()
        print_summary(results)
        report_path = save_report(results)
        logger.info(f"Report saved: {report_path}")
    finally:
        sg_server.stop()
        sa_server.stop()