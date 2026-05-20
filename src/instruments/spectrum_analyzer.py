"""
instruments/spectrum_analyzer.py
----------------------------------
Driver for a SCPI-compatible Spectrum Analyzer.

A spectrum analyzer measures power as a function of frequency.
It is the "eyes" of an RF test system: you use it to verify that the
signal generator (or the DUT) is actually producing what it should.

Common use cases in aerospace and defense test systems:
  - Verify a satellite uplink transmitter hits the correct band and power
  - Check that a radar transmitter is not producing spurious emissions
  - Measure channel power in a communications system test

SCPI subsystems used: SENSe, READ, FETCh
  SENS:FREQ:CENT <value>HZ  — set center frequency
  SENS:FREQ:SPAN <value>HZ  — set frequency span
  SENS:BAND:RES <value>HZ   — set resolution bandwidth (RBW)
  READ:POW?                 — trigger a measurement and return power
  FETCH:POW?                — return last measurement (no new trigger)
"""

from .instrument import Instrument


class SpectrumAnalyzer(Instrument):
    """
    Driver for a SCPI-compatible Spectrum Analyzer.

    Key concept — RBW (Resolution Bandwidth):
      The RBW filter determines the frequency resolution of the analyzer.
      Narrower RBW → better frequency resolution, slower sweep.
      Wider RBW   → faster sweep, less resolution.
      Rule of thumb: RBW ≤ Δf/3 to resolve two adjacent signals.

    Typical test workflow:
        with SpectrumAnalyzer("192.168.1.11") as sa:
            sa.reset()
            sa.configure(center_freq_hz=2.4e9, span_hz=10e6)
            sa.set_rbw(100e3)
            power = sa.measure_power()
            print(f"Measured power: {power:.2f} dBm")
    """

    # ── Frequency configuration ───────────────────────────────────────────────

    def set_center_frequency(self, freq_hz: float) -> None:
        """
        Set the center frequency of the display window.
        SCPI: SENS:FREQ:CENT <value>HZ
        """
        self.write(f"SENS:FREQ:CENT {freq_hz:.6E}HZ")
        self.check_errors()

    def get_center_frequency(self) -> float:
        return self.query_float("SENS:FREQ:CENT?")

    def set_span(self, span_hz: float) -> None:
        """
        Set the frequency span (total window width around center frequency).
        SCPI: SENS:FREQ:SPAN <value>HZ
        """
        self.write(f"SENS:FREQ:SPAN {span_hz:.6E}HZ")
        self.check_errors()

    def get_span(self) -> float:
        return self.query_float("SENS:FREQ:SPAN?")

    # ── Resolution bandwidth ──────────────────────────────────────────────────

    def set_rbw(self, rbw_hz: float) -> None:
        """
        Set the Resolution Bandwidth filter.

        Args:
            rbw_hz: RBW in Hz. Typical values: 1e3 (1 kHz) to 5e6 (5 MHz).

        SCPI: SENS:BAND:RES <value>HZ
        """
        self.write(f"SENS:BAND:RES {rbw_hz:.6E}HZ")
        self.check_errors()

    def get_rbw(self) -> float:
        return self.query_float("SENS:BAND:RES?")

    # ── Measurements ──────────────────────────────────────────────────────────

    def measure_power(self) -> float:
        """
        Trigger a new power measurement and return the result.

        READ: prefix in SCPI means initiate + trigger + fetch.
        It is the synchronous, blocking form of measurement.
        Returns power in dBm as float.

        SCPI: READ:POW?
        """
        return self.query_float("READ:POW?")

    def fetch_power(self) -> float:
        """
        Return the result of the last measurement without triggering a new one.
        FETCH: is non-triggering — use when you want the cached result.
        SCPI: FETCH:POW?
        """
        return self.query_float("FETCH:POW?")

    # ── Convenience ───────────────────────────────────────────────────────────

    def configure(self, center_freq_hz: float, span_hz: float) -> None:
        """Configure center frequency and span in one call."""
        self.set_center_frequency(center_freq_hz)
        self.set_span(span_hz)