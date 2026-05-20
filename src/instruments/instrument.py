"""
instruments/instrument.py
--------------------------
Base class that abstracts the VISA transport layer.

In production you would use the `pyvisa` library which calls the
actual NI-VISA runtime installed on the test PC. For this project we
implement the same interface over raw TCP sockets — which is exactly
what VISA does internally for LAN instruments (VXI-11 or HiSLIP protocol
both run over TCP, port 5025 for raw SCPI sockets).

The interface contract this class provides:
  write(cmd)          → send a command, no response expected
  query(cmd)          → send a query, return the response string
  query_float(cmd)    → query and parse as float
  close()             → release the connection

Any code that uses a subclass (SignalGenerator, SpectrumAnalyzer) only
sees this interface. That is the Dependency Inversion principle:
high-level test scripts depend on the abstraction, not on sockets.
"""

import socket
import logging
import time
from typing import Optional

logger = logging.getLogger(__name__)


class InstrumentError(Exception):
    """Raised when the instrument reports an error via its error queue."""
    pass


class ConnectionError(Exception):
    """Raised when the TCP/VISA connection cannot be established."""
    pass


class Instrument:
    """
    Abstract base class for all SCPI instruments.

    Usage:
        instr = Instrument("192.168.1.10", 5025)
        instr.connect()
        idn = instr.query("*IDN?")
        instr.write("*RST")
        instr.close()

    To use with real hardware via pyvisa, replace connect() with:
        rm = pyvisa.ResourceManager()
        self._instr = rm.open_resource("TCPIP0::<host>::5025::SOCKET")
    """

    DEFAULT_TIMEOUT = 5.0
    BUFFER_SIZE = 4096

    def __init__(self, host: str, port: int = 5025, timeout: float = DEFAULT_TIMEOUT):
        self.host = host
        self.port = port
        self.timeout = timeout
        self._socket: Optional[socket.socket] = None
        self._connected = False

    # ── Connection management ─────────────────────────────────────────────────

    def connect(self) -> None:
        """Open the TCP connection to the instrument."""
        try:
            self._socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self._socket.settimeout(self.timeout)
            self._socket.connect((self.host, self.port))
            self._connected = True
            idn = self.query("*IDN?")
            logger.info(f"Connected to: {idn}")
        except (socket.timeout, OSError) as e:
            raise ConnectionError(
                f"Cannot connect to instrument at {self.host}:{self.port} — {e}"
            ) from e

    def close(self) -> None:
        """Release the connection. Always call in finally blocks."""
        if self._socket:
            try:
                self._socket.close()
            except OSError:
                pass
            self._connected = False
            logger.info(f"Connection to {self.host}:{self.port} closed.")

    def __enter__(self):
        """Context manager support: `with Instrument(...) as instr:`"""
        self.connect()
        return self

    def __exit__(self, *_):
        self.close()

    # ── Core SCPI communication ───────────────────────────────────────────────

    def write(self, command: str) -> None:
        """
        Send a SCPI command. No response expected.
        Commands modify instrument state (frequency, power, output state...).
        SCPI wire format: ASCII text + newline terminator.
        """
        if not self._connected:
            raise ConnectionError("Instrument is not connected.")
        raw = (command.strip() + "\n").encode("ascii")
        logger.debug(f"→ WRITE: {command!r}")
        self._socket.sendall(raw)

    def query(self, command: str) -> str:
        """
        Send a SCPI query and return the response string.
        Queries always end with '?' per SCPI standard.
        """
        if not command.strip().endswith("?"):
            logger.warning(
                f"query() called with non-query command: {command!r}. "
                "Use write() for commands without a response."
            )
        self.write(command)
        return self._read_response()

    def query_float(self, command: str) -> float:
        """Query and parse response as float. Common for measurements."""
        return float(self.query(command))

    def reset(self) -> None:
        """*RST — Reset to factory defaults. Good practice before a test."""
        self.write("*RST")
        time.sleep(0.1)

    def clear(self) -> None:
        """*CLS — Clear status registers and error queue."""
        self.write("*CLS")

    def check_errors(self) -> None:
        """
        Read the instrument error queue and raise if any errors are present.

        SCPI instruments maintain an error queue (up to 20 errors typically).
        Best practice: call after critical operations to detect problems early.
        NI TestStand with IVI drivers does this automatically after every step.
        """
        error = self.query("SYST:ERR?")
        if not error.startswith("+0") and not error.startswith("0"):
            raise InstrumentError(f"Instrument error: {error}")

    def identify(self) -> dict:
        """
        Parse *IDN? response into a structured dict.
        IDN format (IEEE 488.2): Manufacturer,Model,Serial,Firmware
        """
        idn = self.query("*IDN?")
        parts = [p.strip() for p in idn.split(",")]
        return {
            "manufacturer": parts[0] if len(parts) > 0 else "unknown",
            "model":        parts[1] if len(parts) > 1 else "unknown",
            "serial":       parts[2] if len(parts) > 2 else "unknown",
            "firmware":     parts[3] if len(parts) > 3 else "unknown",
        }

    # ── Internal ──────────────────────────────────────────────────────────────

    def _read_response(self) -> str:
        """
        Read a newline-terminated response from the instrument.
        Handles partial TCP reads (recv() may return less than full response).
        """
        response = b""
        while not response.endswith(b"\n"):
            chunk = self._socket.recv(self.BUFFER_SIZE)
            if not chunk:
                raise ConnectionError("Instrument closed the connection unexpectedly.")
            response += chunk
        result = response.decode("ascii").strip()
        logger.debug(f"← READ: {result!r}")
        return result