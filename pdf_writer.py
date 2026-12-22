"""A very small PDF maker, so Folder Compare needs nothing extra installed.

It can only do what the report needs: headings, paragraphs, bullets and tables on
US Letter pages. It uses Helvetica, which every PDF reader has built in.
"""

import zlib

PAGE_WIDTH, PAGE_HEIGHT = 612, 792
LEFT, RIGHT, TOP, BOTTOM = 54, 558, 740, 62
WIDTH = RIGHT - LEFT

INK = (0.13, 0.17, 0.15)
FOREST = (0.137, 0.286, 0.227)
LINE = (0.80, 0.84, 0.81)
SHADE = (0.93, 0.95, 0.93)
WHITE = (1, 1, 1)

# How wide each letter is, in thousandths of the text size, for characters 32 to 255.
_REGULAR = [int(width) for width in """
    278 278 355 556 556 889 667 191 333 333 389 584 278 333 278 278 556 556 556 556 556
    556 556 556 556 556 278 278 584 584 584 556 1015 667 667 722 722 667 611 778 722 278
    500 667 556 833 722 778 667 778 722 667 611 722 667 944 667 667 611 278 278 278 469
    556 333 556 556 500 556 556 278 556 556 222 222 500 222 833 556 556 556 556 333 500
    278 556 500 722 500 500 500 334 260 334 584 350 556 350 222 556 333 1000 556 556 333
    1000 667 333 1000 350 611 350 350 222 222 333 333 350 556 1000 333 1000 500 333 944
    350 500 667 278 333 556 556 556 556 260 556 333 737 370 556 584 333 737 333 400 584
    333 333 333 556 537 278 333 333 365 556 834 834 834 611 667 667 667 667 667 667 1000
    722 667 667 667 667 278 278 278 278 722 722 778 778 778 778 778 584 778 722 722 722
    722 667 667 611 556 556 556 556 556 556 889 500 556 556 556 556 278 278 278 278 556
    556 556 556 556 556 556 584 611 556 556 556 556 500 556 500
""".split()]
_BOLD = [int(width) for width in """
    278 333 474 556 556 889 722 238 333 333 389 584 278 333 278 278 556 556 556 556 556
    556 556 556 556 556 333 333 584 584 584 611 975 722 722 722 722 667 611 778 722 278
    556 722 611 833 722 778 667 778 722 667 611 722 667 944 667 667 611 333 278 333 584
    556 333 556 611 556 611 556 333 611 611 278 278 556 278 889 611 611 611 611 389 556
    333 611 556 778 556 556 500 389 280 389 584 350 556 350 278 556 500 1000 556 556 333
    1000 667 333 1000 350 611 350 350 278 278 500 500 350 556 1000 333 1000 556 333 944
    350 500 667 278 333 556 556 556 556 280 556 333 737 370 556 584 333 737 333 400 584
    333 333 333 611 556 278 333 333 365 556 834 834 834 611 722 722 722 722 722 722 1000
    722 667 667 667 667 278 278 278 278 722 722 778 778 778 778 778 584 778 722 722 722
    722 667 667 611 556 556 556 556 556 556 889 556 556 556 556 556 278 278 278 278 611
    611 611 611 611 611 611 584 611 611 611 611 611 556 611 556
""".split()]


def _encode(text):
    """PDF's built-in fonts only have Western letters. Others become a question mark."""
    return "".join(c if c >= " " else " " for c in text).encode("cp1252", "replace")


def text_width(text, size, bold=False):
    widths = _BOLD if bold else _REGULAR
    return sum(widths[code - 32] for code in _encode(text)) * size / 1000


def wrap(text, width, size, bold=False):
    """Split text into lines that fit, breaking inside a word only if it is too long."""
    lines = []
    line = ""
    for word in text.split(" "):
        longer = line + " " + word if line else word
        if text_width(longer, size, bold) <= width:
            line = longer
            continue
        if line:
            lines.append(line)
        while text_width(word, size, bold) > width:
            end = len(word)
            while end > 1 and text_width(word[:end], size, bold) > width:
                end -= 1
            lines.append(word[:end])
            word = word[end:]
        line = word
    lines.append(line)
    return lines


class Pdf:
    def __init__(self, title):
        self.title = title
        self.pages = []
        self._new_page()

    # ---- drawing

    def _new_page(self):
        self.pages.append([])
        self.y = TOP

    def _need(self, height):
        if self.y - height < BOTTOM:
            self._new_page()

    def _text(self, x, y, text, size, bold=False, colour=INK, page=None):
        safe = _encode(text)
        for special in (b"\\", b"(", b")"):
            safe = safe.replace(special, b"\\" + special)
        if page is None:
            page = self.pages[-1]
        page.append(
            "BT /{} {} Tf {:.3f} {:.3f} {:.3f} rg {:.2f} {:.2f} Td (".format(
                "F2" if bold else "F1", size, *colour, x, y).encode("ascii") + safe + b") Tj ET")

    def _box(self, x, y, width, height, colour):
        self.pages[-1].append("{:.3f} {:.3f} {:.3f} rg {:.2f} {:.2f} {:.2f} {:.2f} re f".format(
            *colour, x, y, width, height).encode("ascii"))

    # ---- what the report uses

    def heading(self, text, size=12.5, room=130):
        """room keeps a heading from being left at the bottom of a page, away from its table."""
        self._need(size + room)
        self.y -= size + (10 if self.y < TOP else 0)
        self._text(LEFT, self.y, text, size, True, FOREST)
        self.y -= 7

    def paragraph(self, text, size=9.5, bold=False, after=6, indent=0, bullet=False):
        for number, line in enumerate(wrap(text, WIDTH - indent, size, bold)):
            self._need(size + 4)
            self.y -= size + 3
            if bullet and number == 0:
                self._text(LEFT, self.y, "\u2022", size)
            self._text(LEFT + indent, self.y, line, size, bold)
        self.y -= after

    def bullet(self, text):
        self.paragraph(text, indent=10, bullet=True, after=3)

    def table(self, headers, rows, shares, total_row=False):
        """shares is each column's part of the width. A negative share means the
        column is lined up on the right, for numbers."""
        size, pad, leading = 8.5, 5, 10.5
        whole = sum(abs(share) for share in shares)
        widths = [WIDTH * abs(share) / whole for share in shares]

        def draw(cells, bold, colour, fill):
            wrapped = [wrap(str(cell), width - 2 * pad, size, bold)
                       for cell, width in zip(cells, widths)]
            # A row taller than a page can't happen: names are at most a few lines.
            height = leading * max(map(len, wrapped)) + 6
            if self.y - height < BOTTOM:
                self._new_page()
                if fill != FOREST:
                    draw(headers, True, WHITE, FOREST)
            self.y -= height
            if fill:
                self._box(LEFT, self.y, WIDTH, height, fill)
            self._box(LEFT, self.y, WIDTH, 0.5, LINE)
            x = LEFT
            for lines, width, share in zip(wrapped, widths, shares):
                y = self.y + height - leading + 0.5
                for line in lines:
                    left = x + pad
                    if share < 0:
                        left = x + width - pad - text_width(line, size, bold)
                    self._text(left, y, line, size, bold, colour)
                    y -= leading
                x += width

        self._need(50)
        self.y -= 3
        draw(headers, True, WHITE, FOREST)
        for number, row in enumerate(rows):
            last = total_row and number == len(rows) - 1
            draw(row, last, INK, SHADE if last else None)
        self.y -= 8

    # ---- saving

    def save(self, path):
        for number, page in enumerate(self.pages, 1):
            label = "Page {} of {}".format(number, len(self.pages))
            self._text(LEFT, 36, self.title, 8, page=page)
            self._text(RIGHT - text_width(label, 8), 36, label, 8, page=page)

        first_page = 6
        kids = " ".join("{} 0 R".format(first_page + 2 * n) for n in range(len(self.pages)))
        font = "<< /Type /Font /Subtype /Type1 /BaseFont /{} /Encoding /WinAnsiEncoding >>"
        title = _encode(self.title).replace(b"\\", b"").replace(b"(", b"").replace(b")", b"")
        objects = [
            b"<< /Type /Catalog /Pages 2 0 R >>",
            "<< /Type /Pages /Kids [{}] /Count {} >>".format(kids, len(self.pages)).encode("ascii"),
            font.format("Helvetica").encode("ascii"),
            font.format("Helvetica-Bold").encode("ascii"),
            b"<< /Title (" + title + b") /Creator (Folder Compare) >>",
        ]
        for number, page in enumerate(self.pages):
            objects.append((
                "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {} {}] /Contents {} 0 R "
                "/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> >>").format(
                    PAGE_WIDTH, PAGE_HEIGHT, first_page + 2 * number + 1).encode("ascii"))
            data = zlib.compress(b"\n".join(page))
            objects.append("<< /Length {} /Filter /FlateDecode >>\nstream\n".format(
                len(data)).encode("ascii") + data + b"\nendstream")

        out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        places = []
        for number, content in enumerate(objects, 1):
            places.append(len(out))
            out += "{} 0 obj\n".format(number).encode("ascii") + content + b"\nendobj\n"
        start = len(out)
        out += "xref\n0 {}\n0000000000 65535 f \n".format(len(objects) + 1).encode("ascii")
        for place in places:
            out += "{:010d} 00000 n \n".format(place).encode("ascii")
        out += "trailer\n<< /Size {} /Root 1 0 R /Info 5 0 R >>\nstartxref\n{}\n%%EOF\n".format(
            len(objects) + 1, start).encode("ascii")
        with open(path, "wb") as file:
            file.write(out)
