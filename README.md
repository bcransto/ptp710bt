# ptp710bt

An open source driver and command line tool for the Brother P-touch CUBE Plus
(**PT-P710BT**) label printer over USB. It speaks the printer's raster protocol
directly through libusb, so no Brother software or CUPS queue is needed.

Tested on macOS (Apple Silicon) with 12 mm and 24 mm tape. It should also work on Linux.

## Install

```bash
brew install libusb        # macOS; on Debian/Ubuntu: apt install libusb-1.0-0
uv sync                    # or: pip install .
```

On Linux you need permission to open the device, for example with a udev rule:

```
SUBSYSTEM=="usb", ATTR{idVendor}=="04f9", ATTR{idProduct}=="20af", MODE="0666"
```

## Use

```bash
uv run ptp710 status
uv run ptp710 text "Hello world"
uv run ptp710 text "Line one\nLine two" --font-size 48
uv run ptp710 text "Fixed length" --length 60
uv run ptp710 image logo.png
uv run ptp710 text "Check first" --preview label.png
```

Text is scaled to fill the tape unless you pass `--font-size` (in dots; the
printer is 180 dpi). Images are scaled so their height matches the tape's
printable height, and their width runs along the tape.

Common options for `text` and `image`:

| Option | Effect |
| --- | --- |
| `-n N` | print N copies |
| `-l`, `--length MM` | fixed label length, margins included; content is centred and shrunk to fit |
| `--margin MM` | blank feed at each end (default 2 mm) |
| `--chain` | skip the final feed and cut, saving tape on the next label |
| `--no-cut` | do not cut between labels |
| `--mirror` | mirror the print |
| `--preview FILE.png` | write the label image instead of printing |
| `--tape MM` | tape width for `--preview` when no printer is attached |

The tape width is read from the printer, so there is nothing to configure.

The cutter sits about 25 mm past the print head, so every label printed after
a cut starts with that much blank tape. `--chain` avoids it: the label stays
in the printer and comes out when the next one is printed.

## Print from another machine

If the printer is attached to an always-on machine, `scripts/label` prints a
text label on it from anywhere you have SSH access. Install `ptp710` on the
machine with the printer, make sure it is on the `PATH` for SSH commands, then
on the machine you are typing at:

```bash
export PTP710_HOST=printer-host     # the SSH host the printer is attached to
scripts/label Spare HDMI cables
scripts/label -l 60 -n 2 Spare HDMI cables
```

Every argument is passed to `ptp710 text` unchanged, so all of its options
work. Text that starts with a dash needs `--` in front of it:
`scripts/label -- -5 degrees`. Set `PTP710_CMD` if the command lives somewhere
else on the remote machine. Copy or symlink the script onto your `PATH` to use
it as plain `label`.

### macOS shortcut

`shortcut/Print Label.shortcut` wraps this in a Shortcuts app shortcut that
asks for the label text and a length (a number of mm, or `auto`), so you can
print from the menu bar, a keyboard shortcut or Spotlight.

1. Put a `label` command at `~/.local/bin/label` that prints without needing
   any environment set up, for example a wrapper around `scripts/label`:

   ```bash
   #!/bin/zsh
   PTP710_HOST=printer-host exec /path/to/ptp710bt/scripts/label "$@"
   ```

   To print on a printer attached to the same Mac instead, make it
   `exec ptp710 text "$@"`.
2. In Shortcuts, turn on Settings → Advanced → Allow Running Scripts.
3. Open `Print Label.shortcut` and choose Add Shortcut. The first run asks
   for permission to run a shell script.

The shortcut's script is `shortcut/print-label.zsh`; after changing it,
rebuild the shortcut with `python3 shortcut/build.py`.

### iPhone and iPad shortcut

`shortcut/Print Label over SSH.shortcut` does the same from a phone or tablet
(or a Mac). It cannot run a local script there, so it logs in to the machine
with the printer over SSH and runs `shortcut/print-label-ssh.sh` on it.

1. On the machine with the printer, turn on SSH (macOS: System Settings →
   General → Sharing → Remote Login) and make sure `ptp710` is on the `PATH`
   for SSH commands.
2. Open the shortcut and choose Add Shortcut. It asks for that machine's host
   name or address and your user name on it.
3. On the phone, turn on Settings → Apps → Shortcuts → Advanced → Allow
   Running Scripts.
4. Edit the shortcut, expand the "Run script over SSH" step, tap SSH Key and
   copy the public key. Add it as a line in `~/.ssh/authorized_keys` on the
   machine with the printer.

The phone has to be able to reach that machine, so a `.local` name only works
on the same network.

A key in `authorized_keys` normally allows a full login. To limit the phone's
key to printing labels, put this in front of it on the same line, with the
path to your checkout:

```
restrict,pty,command="/bin/sh /path/to/ptp710bt/shortcut/print-label-ssh.sh"
```

The server then runs that script whatever the shortcut sends.

## Use from Python

```python
from PIL import Image
from ptp710bt import UsbPrinter, build_page, image_to_raster

with UsbPrinter() as printer:
    status = printer.status()
    img = Image.open("label.png")          # height <= status.pins
    lines = image_to_raster(img, status.tape_mm)
    printer.print_pages([build_page(lines, status.tape_mm)])
```

## How it works

- `protocol.py` builds the command stream and parses the 32-byte status
  block. It has no I/O, so it is covered by unit tests (`uv run pytest`).
- `usb_transport.py` claims the printer-class USB interface and moves bytes.
- `render.py` turns text and image files into label-sized images.

The head has 128 pins at 180 dpi. Each raster line is 16 bytes, PackBits
compressed, one line per dot of label length. Printable pins by tape width:

| Tape | 3.5 mm | 6 mm | 9 mm | 12 mm | 18 mm | 24 mm |
| --- | --- | --- | --- | --- | --- | --- |
| Pins | 24 | 32 | 50 | 70 | 112 | 128 |

## Limits

- USB only; Bluetooth is not implemented.
- Only 12 mm and 24 mm tape have been tested on a real printer.
- One printer model (USB ID `04f9:20af`).

## License

MIT
