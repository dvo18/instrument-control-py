"""
instruments/signal_generator.py
---------------------------------
Driver for a SCPI-compatible RF Signal Generator.

A signal generator produces an RF carrier at a configured frequency and
power level. It is used in automated test systems to stimulate the
Device Under Test (DUT).

Common use cases in aerospace and defense test systems:
  - Feed a known signal into a radar receiver to verify its sensitivity
  - Inject a GPS-band signal to test satellite receiver lock acquisition
  - Generate a chirp waveform to test radar signal processing algorithms

SCPI subsystem used: SOURce
  SOUR:FREQ <value>HZ   — set carrier frequency
  SOUR:POW <value> DBM  — set output power in dBm
  OUTP ON|OFF           — enable/disable RF output
"""

from .instrument import Instrument


class SignalGenerator(Instrument):
    """
    Driver for a SCPI-compatible RF Signal Generator.

    Typical test workflow:
        with SignalGenerator("192.168.1.10") as sg:
            sg.reset()
            sg.set_frequency(2.4e9)   # 2.4 GHz
            sg.set_power(-20.0)       # -20 dBm
            sg.enable_output()
            # ... run DUT tests ...
            sg.disable_output()
    """

    # ── Frequency ─────────────────────────────────────────────────────────────

    def set_frequency(self, freq_hz: float) -> None:
        """
        Set the CW carrier frequency.

        Args:
            freq_hz: Frequency in Hz. E.g. 1e9 for 1 GHz.

        SCPI: SOUR:FREQ <value>HZ
        The HZ suffix makes the unit explicit — best practice in SCPI.
        """
        self.write(f"SOUR:FREQ {freq_hz:.6E}HZ")
        self.check_errors()

    def get_frequency(self) -> float:
        """
        Query the current frequency setting.
        Returns frequency in Hz as float.
        SCPI: SOUR:FREQ?  →  response example: "1.000000E+09"
        """
        return self.query_float("SOUR:FREQ?")

    # ── Power ─────────────────────────────────────────────────────────────────

    def set_power(self, power_dbm: float) -> None:
        """
        Set the output power level.

        Args:
            power_dbm: Power in dBm. Typical range: -130 to +30 dBm.
                       0 dBm = 1 mW, +10 dBm = 10 mW, -10 dBm = 0.1 mW

        SCPI: SOUR:POW <value> DBM
        """
        self.write(f"SOUR:POW {power_dbm:.2f} DBM")
        self.check_errors()

    def get_power(self) -> float:
        """Query the configured output power. Returns power in dBm."""
        return self.query_float("SOUR:POW?")

    # ── Output control ────────────────────────────────────────────────────────

    def enable_output(self) -> None:
        """
        Enable the RF output.

        Safety note: instruments power up with RF output OFF by default.
        Always configure frequency and power BEFORE enabling output.
        This matches the safe sequencing required in real test procedures.

        SCPI: OUTP ON
        """
        self.write("OUTP ON")
        self.check_errors()

    def disable_output(self) -> None:
        """
        Disable the RF output.
        Always disable when done. Good practice in a finally block.
        SCPI: OUTP OFF
        """
        self.write("OUTP OFF")

    def is_output_enabled(self) -> bool:
        """
        Query whether the RF output is currently active.
        Returns True if ON, False if OFF.
        SCPI: OUTP?  →  response: "1" or "0"
        """
        return self.query("OUTP?") == "1"

    # ── Convenience helpers ───────────────────────────────────────────────────

    def configure(self, freq_hz: float, power_dbm: float) -> None:
        """
        Configure frequency and power in one call.
        Does NOT enable the output — explicit enable is required.
        This separation is intentional: avoids accidental RF emission.
        """
        self.set_frequency(freq_hz)
        self.set_power(power_dbm)

    def safe_configure_and_enable(self, freq_hz: float, power_dbm: float) -> None:
        """
        Configure and enable output in the correct safe sequence:
          1. Disable output  (ensure clean starting state)
          2. Set frequency
          3. Set power
          4. Enable output

        This sequence prevents transient RF signals during reconfiguration,
        which can damage the DUT or produce false measurements in sensitive
        receivers. Standard practice in aerospace and defense test procedures.
        """
        self.disable_output()
        self.set_frequency(freq_hz)
        self.set_power(power_dbm)
        self.enable_output()