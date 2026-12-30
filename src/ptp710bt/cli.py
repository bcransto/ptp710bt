"""Command line interface: ptp710 status | text | image."""

from __future__ import annotations

import argparse
import sys

from . import __version__, protocol, render
from .usb_transport import PrinterError, UsbPrinter


def _add_print_options(p: argparse.ArgumentParser) -> None:
    p.add_argument("-n", "--copies", type=int, default=1, help="number of labels (default 1)")
    p.add_argument("--no-cut", action="store_true", help="do not cut between labels")
    p.add_argument("--half-cut", action="store_true", help="half cut (if the tape supports it)")
    p.add_argument(
        "--chain",
        action="store_true",
        help="do not feed and cut after the last label; saves tape on the next print",
    )
    p.add_argument("--mirror", action="store_true", help="mirror the print")
    p.add_argument(
        "--margin", type=float, default=2.0, metavar="MM",
        help="blank feed at each end of the label in mm (default 2)",
    )
    p.add_argument(
        "-l", "--length", type=float, metavar="MM",
        help="fixed label length in mm, margins included; content is shrunk to fit "
        "(default: as long as the content needs)",
    )
    p.add_argument("--threshold", type=int, default=128, help="black/white cutoff, 0-255")
    p.add_argument(
        "--preview", metavar="FILE.png",
        help="write the label image to a file instead of printing",
    )
    p.add_argument(
        "--tape", type=int, choices=sorted(protocol.TAPE_PINS), metavar="MM",
        help="tape width in mm; only needed with --preview when no printer is attached",
    )
    p.add_argument("--serial", help="USB serial number, if several printers are attached")


def _print(args, make_image) -> int:
    if args.copies < 1:
        raise PrinterError("--copies must be at least 1")
    margin_dots = round(args.margin / 25.4 * protocol.DPI)
    max_width = None
    if args.length is not None:
        max_width = round(args.length / 25.4 * protocol.DPI) - 2 * margin_dots
        if max_width < 8:
            raise PrinterError(
                f"--length {args.length:g} mm is too short for {args.margin:g} mm margins"
            )

    def build_image(pins):
        img = make_image(pins, max_width)
        if max_width is not None:
            img = render.fit_to_length(img, max_width, getattr(args, "align", "center"))
        return img

    if args.preview and args.tape:
        img = build_image(protocol.printable_pins(args.tape))
        img.save(args.preview)
        print(f"wrote {args.preview} ({img.width}x{img.height} px, {args.tape} mm tape)")
        return 0

    with UsbPrinter(serial=args.serial) as printer:
        st = printer.status()
        if st.errors:
            raise PrinterError("printer error: " + ", ".join(st.errors))
        if st.pins is None:
            raise PrinterError(f"no usable tape loaded ({st.media_name}, {st.tape_mm} mm)")
        if args.tape and args.tape != st.tape_mm:
            raise PrinterError(f"--tape {args.tape} given but {st.tape_mm} mm tape is loaded")

        img = build_image(st.pins)
        if args.preview:
            img.save(args.preview)
            print(f"wrote {args.preview} ({img.width}x{img.height} px, {st.tape_mm} mm tape)")
            return 0

        lines = protocol.image_to_raster(img, st.tape_mm, threshold=args.threshold)
        pages = [
            protocol.build_page(
                lines,
                st.tape_mm,
                first_page=i == 0,
                last_page=i == args.copies - 1,
                auto_cut=not args.no_cut,
                half_cut=args.half_cut,
                chain=args.chain,
                mirror=args.mirror,
                margin_dots=margin_dots,
            )
            for i in range(args.copies)
        ]
        length_mm = (len(lines) + 2 * margin_dots) / protocol.DPI * 25.4
        print(
            f"printing {args.copies} x {length_mm:.0f} mm on {st.tape_mm} mm "
            f"{st.media_name} tape...",
            flush=True,
        )
        printer.print_pages(pages)
    print("done")
    return 0


def cmd_status(args) -> int:
    with UsbPrinter(serial=args.serial) as printer:
        st = printer.status()
    print(f"model code : 0x{st.model:02x}")
    print(f"tape       : {st.tape_mm} mm {st.media_name}")
    print(f"colors     : {st.text_color_name} on {st.tape_color_name}")
    print(f"printable  : {st.pins or 0} dots across ({protocol.DPI} dpi)")
    print(f"state      : {'printing' if st.printing else 'ready'}")
    print(f"errors     : {', '.join(st.errors) or 'none'}")
    if args.raw:
        print(f"raw        : {st.raw.hex()}")
    return 1 if st.errors else 0


def cmd_text(args) -> int:
    text = " ".join(args.text)
    return _print(
        args,
        lambda pins, max_width: render.render_text(
            text, pins, font=args.font, font_size=args.font_size, align=args.align,
            max_width=max_width,
        ),
    )


def cmd_image(args) -> int:
    return _print(
        args,
        lambda pins, max_width: render.load_image(
            args.file, pins, rotate=args.rotate, invert=args.invert, max_width=max_width
        ),
    )


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="ptp710", description="Print labels on a Brother PT-P710BT over USB."
    )
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("status", help="show the loaded tape and any errors")
    p.add_argument("--raw", action="store_true", help="also show the raw status bytes")
    p.add_argument("--serial", help="USB serial number, if several printers are attached")
    p.set_defaults(func=cmd_status)

    p = sub.add_parser("text", help="print a text label")
    p.add_argument("text", nargs="+", help="label text; use \\n for a line break")
    p.add_argument("--font", help="path to a .ttf/.otf/.ttc font file")
    p.add_argument("--font-size", type=int, help="font size in dots (default: fill the tape)")
    p.add_argument("--align", choices=("left", "center", "right"), default="center")
    _add_print_options(p)
    p.set_defaults(func=cmd_text)

    p = sub.add_parser("image", help="print an image, scaled to the tape height")
    p.add_argument("file", help="image file (PNG, JPEG, ...)")
    p.add_argument("--rotate", type=int, choices=(0, 90, 180, 270), default=0,
                   help="rotate clockwise before printing")
    p.add_argument("--invert", action="store_true", help="swap black and white")
    _add_print_options(p)
    p.set_defaults(func=cmd_image)

    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (PrinterError, ValueError, OSError) as e:
        print(f"ptp710: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
