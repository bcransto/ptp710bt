"""USB transport for the PT-P710BT, using libusb through pyusb."""

from __future__ import annotations

import ctypes.util
import os
import time

import usb.backend.libusb1
import usb.core
import usb.util

from . import protocol
from .protocol import Status

VENDOR_ID = 0x04F9
PRODUCT_ID = 0x20AF
USB_CLASS_PRINTER = 0x07

_LIBUSB_PATHS = (
    "/opt/homebrew/lib/libusb-1.0.dylib",
    "/usr/local/lib/libusb-1.0.dylib",
    "/opt/local/lib/libusb-1.0.dylib",
)


class PrinterError(RuntimeError):
    pass


def _backend():
    def find(name):
        return ctypes.util.find_library(name) or next(
            (p for p in _LIBUSB_PATHS if os.path.exists(p)), None
        )

    backend = usb.backend.libusb1.get_backend(find_library=find)
    if backend is None:
        raise PrinterError(
            "libusb not found. Install it with 'brew install libusb' (macOS) "
            "or 'apt install libusb-1.0-0' (Linux)."
        )
    return backend


class UsbPrinter:
    """A PT-P710BT on USB. Use as a context manager."""

    def __init__(self, serial: str | None = None, vid: int = VENDOR_ID, pid: int = PRODUCT_ID):
        self.serial = serial
        self.vid = vid
        self.pid = pid
        self.dev = None
        self._intf = None
        self._out = None
        self._in = None
        self._reattach = False

    def __enter__(self) -> "UsbPrinter":
        self.open()
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def open(self) -> None:
        match = {"idVendor": self.vid, "idProduct": self.pid}
        if self.serial:
            match["serial_number"] = self.serial
        dev = usb.core.find(backend=_backend(), **match)
        if dev is None:
            raise PrinterError(
                "PT-P710BT not found on USB. Check the cable and that the printer is on."
            )
        try:
            try:
                cfg = dev.get_active_configuration()
            except usb.core.USBError:
                dev.set_configuration()
                cfg = dev.get_active_configuration()
            intf = usb.util.find_descriptor(cfg, bInterfaceClass=USB_CLASS_PRINTER)
            if intf is None:
                raise PrinterError("device has no printer interface")
            num = intf.bInterfaceNumber
            try:
                if dev.is_kernel_driver_active(num):
                    dev.detach_kernel_driver(num)
                    self._reattach = True
            except (NotImplementedError, usb.core.USBError):
                pass  # not supported on this OS, or nothing to detach
            usb.util.claim_interface(dev, num)

            def endpoint(direction):
                return usb.util.find_descriptor(
                    intf,
                    custom_match=lambda e: usb.util.endpoint_direction(e.bEndpointAddress)
                    == direction
                    and usb.util.endpoint_type(e.bmAttributes) == usb.util.ENDPOINT_TYPE_BULK,
                )

            self._out = endpoint(usb.util.ENDPOINT_OUT)
            self._in = endpoint(usb.util.ENDPOINT_IN)
            if self._out is None or self._in is None:
                raise PrinterError("printer interface is missing a bulk endpoint")
        except usb.core.USBError as e:
            usb.util.dispose_resources(dev)
            raise PrinterError(
                f"could not open the printer: {e}. Another program (a print queue, "
                "Brother's P-touch Editor) may be holding it, or you may need "
                "permission to access USB devices."
            ) from e
        self.dev = dev
        self._intf = num

    def close(self) -> None:
        if self.dev is None:
            return
        try:
            usb.util.release_interface(self.dev, self._intf)
            if self._reattach:
                self.dev.attach_kernel_driver(self._intf)
        except usb.core.USBError:
            pass
        usb.util.dispose_resources(self.dev)
        self.dev = None

    # --- raw I/O ------------------------------------------------------------

    def write(self, data: bytes, timeout_ms: int = 5000) -> None:
        try:
            self._out.write(data, timeout=timeout_ms)
        except usb.core.USBError as e:
            raise PrinterError(f"USB write failed: {e}") from e

    def read_status(self, timeout: float = 2.0) -> Status | None:
        """Wait up to ``timeout`` seconds for a 32-byte status block."""
        deadline = time.monotonic() + timeout
        buf = b""
        while True:
            try:
                buf += bytes(self._in.read(protocol.STATUS_SIZE, timeout=200))
            except usb.core.USBTimeoutError:
                pass
            except usb.core.USBError as e:
                raise PrinterError(f"USB read failed: {e}") from e
            if len(buf) >= protocol.STATUS_SIZE:
                return protocol.parse_status(buf[: protocol.STATUS_SIZE])
            if time.monotonic() >= deadline:
                return None
            if not buf:
                time.sleep(0.05)

    # --- high level ---------------------------------------------------------

    def status(self) -> Status:
        """Reset the printer's command parser and ask what is loaded."""
        self.write(protocol.INVALIDATE + protocol.INITIALIZE + protocol.STATUS_REQUEST)
        st = self.read_status()
        if st is None:
            raise PrinterError("printer did not answer the status request")
        return st

    def print_pages(self, pages: list[bytes], timeout: float = 60.0) -> None:
        """Send prebuilt pages (see ``protocol.build_page``) and wait until done."""
        self.write(b"".join(pages), timeout_ms=30000)
        remaining = len(pages)
        deadline = time.monotonic() + timeout
        while remaining:
            st = self.read_status(timeout=max(0.1, deadline - time.monotonic()))
            if st is None:
                raise PrinterError("timed out waiting for the printer to finish")
            if st.status_type == protocol.STATUS_ERROR or st.errors:
                raise PrinterError("printer error: " + (", ".join(st.errors) or "unknown"))
            if st.status_type == protocol.STATUS_COMPLETED:
                remaining -= 1
