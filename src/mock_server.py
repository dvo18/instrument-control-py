"""
mock_server.py
--------------
Simulates a real SCPI instrument over TCP/IP.

In a real lab, this would be a physical signal generator or spectrum
analyzer sitting on the bench with an IP address. We simulate it so
the project can run without hardware.

The server listens for SCPI text commands, processes them, and returns
responses — exactly as a real instrument would over a VISA/TCP connection.

Why TCP sockets?
  VISA (Virtual Instrument Software Architecture) abstracts the physical
  transport layer. When an instrument is on a LAN, VISA opens a TCP socket
  to port 5025 (the standard SCPI raw socket port) and sends text commands.
  That is exactly what we implement here.
"""

import socket
import threading
import logging
import time
import random

logging.basicConfig(
    level=logging.DEBUG,
    format="%(asctime)s [%(levelname)s] MockServer: %(message)s"
)

# ─────────────────────────────────────────────────────────────────────────────
# Instrument state
# Models the internal state of the instrument: all settings that can
# be configured via SCPI. In a real instrument this lives in firmware.
# ─────────────────────────────────────────────────────────────────────────────
DEFAULT_STATE = {
    # Signal Generator state
    "freq_hz":        1e9,     # 1 GHz default
    "power_dbm":      -10.0,   # -10 dBm default output power
    "rf_output":      False,   # RF output off by default (safety default)
    "modulation":     "NONE",
    # Spectrum Analyzer state
    "center_freq_hz": 1e9,
    "span_hz":        100e6,   # 100 MHz span
    "rbw_hz":         1e6,     # 1 MHz resolution bandwidth
    # Common
    "errors":         [],      # SCPI instruments maintain an error queue
}


class SCPIServer:
    """
    Listens on a TCP port and handles SCPI commands from one or more clients.

    SCPI defines two types of messages:
      - Commands:  set a value     → SOUR:FREQ 1GHZ  (no response)
      - Queries:   request a value → SOUR:FREQ?       (instrument responds)
    Queries always end with '?'. This is fundamental SCPI grammar.
    """

    SCPI_PORT = 5025   # Standard SCPI raw socket port

    def __init__(self, host: str = "127.0.0.1", port: int = SCPI_PORT, shared_state: dict = None):
        self.host = host
        self.port = port
        if shared_state is not None:
            self.state = shared_state
        else:
            self.state = dict(DEFAULT_STATE)
            self.state["errors"] = []
        self._running = False
        self._server_socket = None

    # ── Public API ────────────────────────────────────────────────────────────

    def start(self):
        """Start the server in a background daemon thread."""
        self._server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._server_socket.bind((self.host, self.port))
        self._server_socket.listen(5)
        self._running = True
        thread = threading.Thread(target=self._accept_loop, daemon=True)
        thread.start()
        logging.info(f"Listening on {self.host}:{self.port} (SCPI raw socket)")

    def stop(self):
        self._running = False
        if self._server_socket:
            self._server_socket.close()
        logging.info("Server stopped.")

    # ── Connection handling ───────────────────────────────────────────────────

    def _accept_loop(self):
        while self._running:
            try:
                client_sock, addr = self._server_socket.accept()
                logging.info(f"Client connected from {addr}")
                t = threading.Thread(
                    target=self._handle_client,
                    args=(client_sock,),
                    daemon=True
                )
                t.start()
            except OSError:
                break

    def _handle_client(self, sock: socket.socket):
        """Read SCPI commands line by line and dispatch them."""
        buffer = ""
        with sock:
            while True:
                try:
                    chunk = sock.recv(1024).decode("ascii")
                    if not chunk:
                        break
                    buffer += chunk
                    while "\n" in buffer:
                        line, buffer = buffer.split("\n", 1)
                        line = line.strip()
                        if line:
                            response = self._process_command(line)
                            if response is not None:
                                sock.sendall((response + "\n").encode("ascii"))
                except (ConnectionResetError, BrokenPipeError):
                    break
        logging.info("Client disconnected.")

    # ── SCPI command dispatcher ───────────────────────────────────────────────

    def _process_command(self, raw: str) -> str | None:
        """
        Parse and execute one SCPI message.
        Returns a string response for queries, None for commands.
        """
        cmd = raw.upper().strip()
        logging.debug(f"← CMD: {cmd!r}")

        # ── IEEE 488.2 Common Commands ────────────────────────────────────────
        if cmd == "*IDN?":
            # Standard identification string: Manufacturer,Model,Serial,Firmware
            return "GENERIC INSTRUMENTS,SG-1000-SIM,SN00000001,1.0.0"

        if cmd == "*RST":
            self.state.clear()
            self.state.update(DEFAULT_STATE)
            self.state["errors"] = []
            return None

        if cmd == "*CLS":
            self.state["errors"] = []
            return None

        if cmd == "SYST:ERR?":
            if self.state["errors"]:
                return self.state["errors"].pop(0)
            return '+0,"No error"'

        # ── Source (Signal Generator) commands ───────────────────────────────
        if cmd.startswith("SOUR:FREQ") or cmd.startswith("FREQ"):
            return self._handle_freq(cmd)

        if cmd.startswith("SOUR:POW") or cmd.startswith("POW"):
            return self._handle_power(cmd)

        if cmd.startswith("OUTP"):
            return self._handle_output(cmd)

        # ── Sense / Measurement (Spectrum Analyzer) commands ─────────────────
        if cmd.startswith("SENS:FREQ:CENT") or cmd.startswith("FREQ:CENT"):
            return self._handle_center_freq(cmd)

        if cmd.startswith("SENS:FREQ:SPAN") or cmd.startswith("FREQ:SPAN"):
            return self._handle_span(cmd)

        if cmd.startswith("READ:POW") or cmd == "MEAS:POW?" or cmd == "FETCH:POW?":
            return self._handle_measure_power()

        if cmd.startswith("SENS:BAND:RES") or cmd.startswith("BAND:RES"):
            return self._handle_rbw(cmd)

        # Unknown command → push to error queue (standard instrument behaviour)
        self.state["errors"].append(f'-113,"Undefined header;{raw}"')
        logging.warning(f"Unknown command: {raw!r}")
        return None

    # ── Command handlers ──────────────────────────────────────────────────────

    def _handle_freq(self, cmd: str) -> str | None:
        if cmd.endswith("?"):
            return f"{self.state['freq_hz']:.6E}"
        value_str = cmd.split()[-1]
        self.state["freq_hz"] = self._parse_freq(value_str)
        return None

    def _handle_power(self, cmd: str) -> str | None:
        if cmd.endswith("?"):
            return f"{self.state['power_dbm']:.2f}"
        parts = cmd.split()
        value_str = parts[1].replace("DBM", "").strip() if len(parts) > 1 else "0"
        self.state["power_dbm"] = float(value_str)
        return None

    def _handle_output(self, cmd: str) -> str | None:
        if cmd.endswith("?"):
            return "1" if self.state["rf_output"] else "0"
        val = cmd.split()[-1]
        self.state["rf_output"] = val in ("ON", "1")
        return None

    def _handle_center_freq(self, cmd: str) -> str | None:
        if cmd.endswith("?"):
            return f"{self.state['center_freq_hz']:.6E}"
        value_str = cmd.split()[-1]
        self.state["center_freq_hz"] = self._parse_freq(value_str)
        return None

    def _handle_span(self, cmd: str) -> str | None:
        if cmd.endswith("?"):
            return f"{self.state['span_hz']:.6E}"
        value_str = cmd.split()[-1]
        self.state["span_hz"] = self._parse_freq(value_str)
        return None

    def _handle_rbw(self, cmd: str) -> str | None:
        if cmd.endswith("?"):
            return f"{self.state['rbw_hz']:.6E}"
        value_str = cmd.split()[-1]
        self.state["rbw_hz"] = self._parse_freq(value_str)
        return None

    def _handle_measure_power(self) -> str:
        """
        Simulate a power measurement.
        Adds realistic Gaussian noise (σ = 0.05 dBm) to model instrument
        measurement uncertainty.
        """
        noise = random.gauss(0, 0.05)
        measured = self.state["power_dbm"] + noise
        return f"{measured:.3f}"

    # ── Helpers ───────────────────────────────────────────────────────────────

    @staticmethod
    def _parse_freq(value_str: str) -> float:
        """
        Parse SCPI frequency strings with SI suffixes.
        Supports: 1GHZ, 1E9, 500MHZ, 100KHZ, 1.5GHZ
        """
        s = value_str.upper().strip()
        multipliers = {"GHZ": 1e9, "MHZ": 1e6, "KHZ": 1e3, "HZ": 1.0}
        for suffix, mult in multipliers.items():
            if s.endswith(suffix):
                return float(s[: -len(suffix)]) * mult
        return float(s)


if __name__ == "__main__":
    server = SCPIServer()
    server.start()
    print(f"SCPI mock server running on port {SCPIServer.SCPI_PORT}. Ctrl+C to stop.")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        server.stop()