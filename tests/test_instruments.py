"""
tests/test_instruments.py
--------------------------
Test suite for the instrument control library.

Three levels of tests:
  1. Unit tests        — test individual methods in isolation
  2. Integration tests — test the full stack against the mock server
  3. End-to-end tests  — full measurement workflow

This structure follows the same methodology as unit/integration/system-level
testing under safety-critical standards (e.g. DO-178B/C).
"""

import sys
import os
import time
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from src.mock_server import SCPIServer
from src.instruments import SignalGenerator, SpectrumAnalyzer, InstrumentError
from src.instruments.instrument import Instrument, ConnectionError


# ─────────────────────────────────────────────────────────────────────────────
# Fixtures
# scope="module" → server starts once for all tests in this file (faster)
# ─────────────────────────────────────────────────────────────────────────────

@pytest.fixture(scope="module")
def scpi_server():
    """Start a mock SCPI server once for all tests in this module."""
    server = SCPIServer(host="127.0.0.1", port=15025)
    server.start()
    time.sleep(0.1)
    yield server
    server.stop()


@pytest.fixture
def signal_generator(scpi_server):
    """Provide a connected, reset SignalGenerator for each test."""
    sg = SignalGenerator("127.0.0.1", port=15025)
    sg.connect()
    sg.reset()
    yield sg
    sg.close()


@pytest.fixture
def spectrum_analyzer(scpi_server):
    sa = SpectrumAnalyzer("127.0.0.1", port=15025)
    sa.connect()
    sa.reset()
    yield sa
    sa.close()


# ─────────────────────────────────────────────────────────────────────────────
# 1. Instrument base class
# ─────────────────────────────────────────────────────────────────────────────

class TestInstrumentBase:

    def test_identify_returns_dict(self, signal_generator):
        """*IDN? must parse into manufacturer/model/serial/firmware fields."""
        idn = signal_generator.identify()
        assert "manufacturer" in idn
        assert "model" in idn
        assert "serial" in idn
        assert "firmware" in idn
        # All fields must be non-empty strings
        assert all(isinstance(v, str) and v for v in idn.values())

    def test_reset_restores_default_frequency(self, signal_generator):
        """After *RST, frequency must return to default (1 GHz)."""
        signal_generator.set_frequency(5e9)
        signal_generator.reset()
        freq = signal_generator.get_frequency()
        assert abs(freq - 1e9) < 1e3, f"Expected ~1e9 Hz after reset, got {freq}"

    def test_error_queue_empty_after_cls(self, signal_generator):
        """*CLS must clear the error queue — check_errors should not raise."""
        signal_generator.clear()
        signal_generator.check_errors()

    def test_connection_error_on_unreachable_host(self):
        """Connecting to an unreachable port must raise ConnectionError."""
        instr = Instrument("127.0.0.1", port=19999, timeout=0.5)
        with pytest.raises(ConnectionError):
            instr.connect()

    def test_context_manager_closes_connection(self, scpi_server):
        """Context manager must close the connection on __exit__."""
        with SignalGenerator("127.0.0.1", port=15025) as sg:
            sg.reset()
            assert sg._connected is True
        assert sg._connected is False


# ─────────────────────────────────────────────────────────────────────────────
# 2. Signal Generator
# ─────────────────────────────────────────────────────────────────────────────

class TestSignalGenerator:

    def test_set_and_get_frequency(self, signal_generator):
        """Frequency set/get round-trip must match within 1 Hz tolerance."""
        for freq in [100e6, 1e9, 2.4e9, 5.8e9]:
            signal_generator.set_frequency(freq)
            measured = signal_generator.get_frequency()
            assert abs(measured - freq) < 1.0, (
                f"Frequency mismatch: set {freq:.3E}, got {measured:.3E}"
            )

    def test_set_and_get_power(self, signal_generator):
        """Power set/get round-trip must match within 0.01 dBm tolerance."""
        for pwr in [-30.0, -20.0, -10.0, 0.0]:
            signal_generator.set_power(pwr)
            measured = signal_generator.get_power()
            assert abs(measured - pwr) < 0.01, (
                f"Power mismatch: set {pwr:.2f}, got {measured:.2f}"
            )

    def test_output_enable_disable_toggle(self, signal_generator):
        """RF output state must toggle correctly between ON and OFF."""
        signal_generator.disable_output()
        assert signal_generator.is_output_enabled() is False

        signal_generator.enable_output()
        assert signal_generator.is_output_enabled() is True

        signal_generator.disable_output()
        assert signal_generator.is_output_enabled() is False

    def test_configure_sets_frequency_and_power(self, signal_generator):
        """configure() must set both frequency and power."""
        signal_generator.configure(2.4e9, -15.0)
        assert abs(signal_generator.get_frequency() - 2.4e9) < 1.0
        assert abs(signal_generator.get_power() - (-15.0)) < 0.01

    def test_configure_does_not_enable_output(self, signal_generator):
        """
        configure() must NOT enable RF output.

        This is a safety requirement: calling configure() while the DUT
        is connected must not cause an unintended RF emission.
        """
        signal_generator.disable_output()
        signal_generator.configure(1e9, -10.0)
        assert signal_generator.is_output_enabled() is False, (
            "configure() must not enable RF output — safety requirement"
        )

    def test_safe_configure_and_enable_activates_output(self, signal_generator):
        """safe_configure_and_enable() must leave the output enabled."""
        signal_generator.safe_configure_and_enable(1e9, -20.0)
        assert signal_generator.is_output_enabled() is True
        assert abs(signal_generator.get_frequency() - 1e9) < 1.0
        signal_generator.disable_output()


# ─────────────────────────────────────────────────────────────────────────────
# 3. Spectrum Analyzer
# ─────────────────────────────────────────────────────────────────────────────

class TestSpectrumAnalyzer:

    def test_set_and_get_center_frequency(self, spectrum_analyzer):
        freq = 2.4e9
        spectrum_analyzer.set_center_frequency(freq)
        assert abs(spectrum_analyzer.get_center_frequency() - freq) < 1.0

    def test_set_and_get_span(self, spectrum_analyzer):
        span = 50e6
        spectrum_analyzer.set_span(span)
        assert abs(spectrum_analyzer.get_span() - span) < 1.0

    def test_set_and_get_rbw(self, spectrum_analyzer):
        rbw = 500e3
        spectrum_analyzer.set_rbw(rbw)
        assert abs(spectrum_analyzer.get_rbw() - rbw) < 1.0

    def test_measure_power_returns_float(self, spectrum_analyzer):
        """measure_power() must return a float value."""
        power = spectrum_analyzer.measure_power()
        assert isinstance(power, float)

    def test_measure_power_near_default(self, spectrum_analyzer):
        """Measured power should be near mock default (-10 dBm), within ±1 dBm."""
        power = spectrum_analyzer.measure_power()
        assert -11.0 < power < -9.0, f"Unexpected power reading: {power:.3f} dBm"

    def test_configure_sets_both_parameters(self, spectrum_analyzer):
        """configure() must set both center frequency and span."""
        spectrum_analyzer.configure(center_freq_hz=3.5e9, span_hz=20e6)
        assert abs(spectrum_analyzer.get_center_frequency() - 3.5e9) < 1.0
        assert abs(spectrum_analyzer.get_span() - 20e6) < 1.0


# ─────────────────────────────────────────────────────────────────────────────
# 4. End-to-end measurement workflow
# ─────────────────────────────────────────────────────────────────────────────

class TestMeasurementWorkflow:

    def test_power_accuracy_within_limit(self, scpi_server):
        """
        Full workflow: configure SG, measure with SA, verify within limit.

        This maps directly to a Numeric Limit step in NI TestStand:
        set a value, measure it, compare against a tolerance limit.
        """
        MAX_ERROR_DBM = 0.5

        with SignalGenerator("127.0.0.1", port=15025) as sg, \
             SpectrumAnalyzer("127.0.0.1", port=15025) as sa:

            sg.reset()
            sa.reset()

            SET_POWER = -15.0
            sg.configure(freq_hz=1e9, power_dbm=SET_POWER)
            sg.enable_output()
            sa.configure(center_freq_hz=1e9, span_hz=10e6)

            # Average 5 readings to reduce noise
            readings = [sa.measure_power() for _ in range(5)]
            avg = sum(readings) / len(readings)
            error = abs(avg - SET_POWER)

            sg.disable_output()

            assert error <= MAX_ERROR_DBM, (
                f"Power accuracy FAIL: set={SET_POWER:.1f} dBm, "
                f"measured={avg:.3f} dBm, error={error:.3f} dB > limit {MAX_ERROR_DBM} dB"
            )

    def test_frequency_sequence_no_errors(self, scpi_server):
        """
        Verify frequency changes mid-sequence do not cause instrument errors.
        Tests the robustness of the SCPI state machine.
        """
        freqs = [900e6, 1.8e9, 2.4e9, 5.8e9]

        with SignalGenerator("127.0.0.1", port=15025) as sg:
            sg.reset()
            for freq in freqs:
                sg.set_frequency(freq)
                read_back = sg.get_frequency()
                assert abs(read_back - freq) < 1.0
                sg.check_errors()   # must not raise after each change