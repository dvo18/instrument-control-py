# instrument-control-py

Python library for automated control of RF test instruments using the **SCPI protocol over TCP/IP**. Includes a full mock server that simulates instrument hardware, enabling development and testing without physical equipment.

---

## Overview

In professional RF test environments, instruments (signal generators, spectrum analyzers, oscilloscopes) expose a text-based command interface called **SCPI** (*Standard Commands for Programmable Instruments*, IEEE 488.2). Commands are sent as ASCII strings over a transport layer abstracted by **VISA** (*Virtual Instrument Software Architecture*).

```
Test Script (Python)
       │
       ▼
  Instrument class         ← VISA transport abstraction (this library)
       │  TCP socket — port 5025 (SCPI raw socket standard)
       ▼
  Physical Instrument      ← or SCPIServer mock (included)
```

This project implements:
- The **VISA transport layer** over raw TCP sockets
- **SCPI drivers** for a Signal Generator and Spectrum Analyzer
- A **mock server** simulating instrument behaviour (error queues, state, measurement noise)
- A **power sweep measurement script** — a standard RF verification procedure
- A **full pytest suite** with unit, integration, and end-to-end tests

---

## Project Structure

```
instrument-control-py/
├── src/
│   ├── mock_server.py              # SCPI instrument simulator (TCP server)
│   └── instruments/
│       ├── __init__.py
│       ├── instrument.py           # Base class — VISA/TCP abstraction
│       ├── signal_generator.py     # Signal Generator SCPI driver
│       └── spectrum_analyzer.py    # Spectrum Analyzer SCPI driver
├── scripts/
│   └── power_sweep.py              # Automated power sweep measurement
├── tests/
│   └── test_instruments.py         # 19 pytest tests (unit + integration)
├── reports/                        # CSV test reports (auto-generated)
├── Makefile
├── .gitignore
└── README.md
```

---

## Setup

```bash
git clone https://github.com/<your-username>/instrument-control-py.git
cd instrument-control-py
make install
```

---

## Usage

### Run the automated power sweep

```bash
make run
```

Starts two mock instrument servers, performs a -30 dBm to 0 dBm power sweep in 5 dBm steps at 1 GHz, and saves a CSV report to `reports/`.

```
Starting power sweep: -30.0 to 0.0 dBm in 5.0 dBm steps
Carrier frequency: 1.000 GHz
───────────────────────────────────────────────────────
   Set (dBm)   Meas (dBm)   Error (dB)   Result
───────────────────────────────────────────────────────
       -10.0       -9.979       +0.021 ✓   PASS
...
════════════════════════════════════════
TEST SUMMARY
════════════════════════════════════════
```

### Run the test suite

```bash
make test
```

```
PASSED  TestInstrumentBase::test_identify_returns_dict
PASSED  TestInstrumentBase::test_reset_restores_default_frequency
PASSED  TestInstrumentBase::test_error_queue_empty_after_cls
PASSED  TestInstrumentBase::test_connection_error_on_unreachable_host
PASSED  TestInstrumentBase::test_context_manager_closes_connection
PASSED  TestSignalGenerator::test_set_and_get_frequency
PASSED  TestSignalGenerator::test_set_and_get_power
PASSED  TestSignalGenerator::test_output_enable_disable_toggle
PASSED  TestSignalGenerator::test_configure_sets_frequency_and_power
PASSED  TestSignalGenerator::test_configure_does_not_enable_output
PASSED  TestSignalGenerator::test_safe_configure_and_enable_activates_output
PASSED  TestSpectrumAnalyzer::test_set_and_get_center_frequency
PASSED  TestSpectrumAnalyzer::test_set_and_get_span
PASSED  TestSpectrumAnalyzer::test_set_and_get_rbw
PASSED  TestSpectrumAnalyzer::test_measure_power_returns_float
PASSED  TestSpectrumAnalyzer::test_measure_power_near_default
PASSED  TestSpectrumAnalyzer::test_configure_sets_both_parameters
PASSED  TestMeasurementWorkflow::test_power_accuracy_within_limit
PASSED  TestMeasurementWorkflow::test_frequency_sequence_no_errors

19 passed
```

### Use the library directly

```python
import time
from src.mock_server import SCPIServer
from src.instruments import SignalGenerator, SpectrumAnalyzer

server = SCPIServer(port=5025)
server.start()
time.sleep(0.1)

with SignalGenerator("127.0.0.1", port=5025) as sg:
    sg.reset()
    sg.safe_configure_and_enable(freq_hz=2.4e9, power_dbm=-20.0)
    print(f"Frequency : {sg.get_frequency()/1e9:.3f} GHz")
    print(f"Power     : {sg.get_power():.1f} dBm")
    print(f"Output    : {'ON' if sg.is_output_enabled() else 'OFF'}")
    sg.disable_output()

server.stop()
```

### Use with real hardware

Replace the mock server with a real instrument. Only the `connect()` call changes — swap the socket transport for `pyvisa`:

```python
import pyvisa
rm = pyvisa.ResourceManager()
self._instr = rm.open_resource("TCPIP0::<instrument-ip>::5025::SOCKET")
```

Everything else (SCPI commands, drivers, test scripts) remains identical.

---

## Key Design Decisions

### Raw TCP sockets instead of pyvisa
The NI-VISA runtime requires hardware drivers and a system-level installation. Using raw sockets makes the project self-contained and runnable anywhere with zero dependencies, while implementing the exact same wire protocol. The `Instrument` base class is designed so that migrating to pyvisa requires changing only 3 lines in `connect()`.

### check_errors() after every write
SCPI instruments maintain an asynchronous error queue. An instrument can accept a command, execute it incorrectly, and push an error to the queue without notifying the client. Polling `SYST:ERR?` after critical operations is the pattern used by NI TestStand's IVI driver layer and is standard practice in safety-critical test systems.

### disable_output() before reconfiguring
Generating transient RF signals during instrument reconfiguration can damage the Device Under Test (DUT) or produce false measurements. `safe_configure_and_enable()` enforces the sequence: OFF → configure → ON. This mirrors safe-sequencing requirements in aerospace test procedures.

### Measurement noise simulation
The mock server adds Gaussian noise (σ = 0.05 dBm) to power measurements, modelling real instrument measurement uncertainty. This validates that averaging multiple readings reduces noise — a standard technique in precision RF measurements.

---

## SCPI Command Reference

| Command | Type | Description |
|---|---|---|
| `*IDN?` | Query | Instrument identification (Manufacturer, Model, Serial, Firmware) |
| `*RST` | Write | Reset to factory defaults |
| `*CLS` | Write | Clear error queue and status registers |
| `SYST:ERR?` | Query | Read and remove next error from queue |
| `SOUR:FREQ <val>HZ` | Write | Set carrier frequency |
| `SOUR:FREQ?` | Query | Get current frequency (Hz) |
| `SOUR:POW <val> DBM` | Write | Set output power |
| `SOUR:POW?` | Query | Get current power (dBm) |
| `OUTP ON\|OFF` | Write | Enable / disable RF output |
| `OUTP?` | Query | Get output state (1 = ON, 0 = OFF) |
| `SENS:FREQ:CENT <val>HZ` | Write | Set spectrum analyzer center frequency |
| `SENS:FREQ:SPAN <val>HZ` | Write | Set frequency span |
| `SENS:BAND:RES <val>HZ` | Write | Set resolution bandwidth (RBW) |
| `READ:POW?` | Query | Trigger measurement and return power (dBm) |
| `FETCH:POW?` | Query | Return last measurement without new trigger |

---

## Concepts

**SCPI** (*Standard Commands for Programmable Instruments*) — IEEE 488.2 standard text protocol for controlling test instruments. Commands are ASCII strings. Queries end with `?`.

**VISA** (*Virtual Instrument Software Architecture*) — abstraction layer over physical transports (USB, GPIB, LAN). When an instrument is on a LAN, VISA communicates via TCP on port 5025.

**dBm** — power unit: decibels relative to 1 milliwatt. 0 dBm = 1 mW. Used universally in RF measurements.

**RBW** (*Resolution Bandwidth*) — filter width of the spectrum analyzer. Determines the minimum frequency separation between two signals that can be resolved as distinct.

**DUT** (*Device Under Test*) — the hardware being tested by the automated test system.

---

## Author

Diego Velázquez · [LinkedIn](https://linkedin.com/in/diegovelazquezortuno) · [GitHub](https://github.com/dvo18)