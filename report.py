"""Saves the results: a PDF report, a CSV list of every file, and an R script.

Nothing here changes the compared folders. save_all refuses to write inside them.
"""

import csv
import datetime
import os
import re
from collections import Counter, namedtuple

import compare
from pdf_writer import Pdf

PDF_NAME = "Report.pdf"
CSV_NAME = "File list.csv"
R_NAME = "Copy move or delete files.R"
R_TEMPLATE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "r_template.R")
EXCEL_ROWS = 1048576

CSV_COLUMNS = ["Folder", "Missing", "Result", "Collection", "Subfolder", "File",
               "Size_bytes", "Year", "Copies_in_same_folder", "Full_path",
               "Found_in_other_folder", "Notes"]

SAME = "Same place in both"
MOVED = "Different subfolder, same name and size"
RESIZED = "Same place, different size"
RENAMED = "Same contents, different place or name"  # these three are for exact contents
CHANGED = "Same place, different contents"
UNREAD = "Contents could not be checked"
ONLY = "Only in {}"

# A year on its own, or at the start of a date such as 20260601.
_YEAR = re.compile(r"(?<!\d)((?:19[89]|20\d)\d)(?=\D|$|(?:0[1-9]|1[0-2])[0-3]\d(?!\d))")

# The most rows of each kind to put in the PDF. The CSV always has everything.
MOST_COLLECTIONS = 60
MOST_EXAMPLES = 10
MOST_SKIPPED = 20
MOST_PLACES = 5


class CannotSave(Exception):
    """Explains, in words for the user, why the files were not saved."""


class Totals:
    """What the report says about one of the two folders."""

    def __init__(self):
        self.results = Counter()
        self.kinds = Counter()
        self.bytes = 0
        self.empty = 0
        self.years = Counter()
        self.collections = {}  # name: [files, missing, bytes]
        self.moved_examples = []
        self.duplicated = 0
        self.extra_copies = 0
        self.extra_bytes = 0
        self.duplicate_places = {}  # places: [extra copies, extra bytes]


def _show(path):
    return compare.display(path).replace(os.sep, " \\ ") if path else "(top level)"


def _collection(folder):
    return folder.split(os.sep, 1)[0]


def _place(folder):
    """The first two levels of a folder's path, for describing where duplicates are."""
    return os.sep.join(folder.split(os.sep)[:2])


def find_year(folder, name, latest):
    """Guess the year from the file name, or else from the closest folder name."""
    for part in [name] + folder.split(os.sep)[::-1]:
        for year in _YEAR.findall(part):
            if int(year) <= latest:
                return year
    return ""


def _kind(name):
    name = name.lower()
    if name.endswith(compare.FILE_TYPES["photos"].extensions):
        return "Photos"
    return "Sound recordings" if name.endswith(".wav") else "Other files"


class _Index:
    """Looks up where files are in one scan."""

    def __init__(self, scan, check):
        self.scan = scan
        # Where each key is: one place, or a list of places. A place is the folder, or
        # when matching by contents the whole path, because the name can differ too.
        self.places = {}
        self.keys = {}  # folder in lower case: {name in lower case: keys}
        for folder, photos in scan.folders.items():
            check()
            here = self.keys.setdefault(folder.lower(), {})
            for photo in photos:
                key = scan.key(folder, photo)
                name = photo.name.lower()
                here[name] = here.get(name, ()) + (key,)
                place = folder if scan.contents is None else os.path.join(folder, photo.name)
                already = self.places.get(key)
                if already is None:
                    self.places[key] = place
                elif isinstance(already, list):
                    already.append(place)
                else:
                    self.places[key] = [already, place]

    def find(self, key):
        found = self.places.get(key)
        return found if isinstance(found, list) else [] if found is None else [found]

    def path(self, place, photo):
        return place if self.scan.contents is not None else os.path.join(place, photo.name)

    def folder(self, place):
        return place if self.scan.contents is None else os.path.dirname(place)


def _write_side(letter, own, other, match_by, writer, check):
    """Write one folder's files to the CSV, adding them up for the PDF on the way."""
    scan = own.scan
    by_contents = match_by == "contents"
    moved, changed = (RENAMED, CHANGED) if by_contents else (MOVED, RESIZED)
    totals = Totals()
    latest = datetime.date.today().year + 1
    for folder in sorted(scan.folders, key=str.lower):
        check()
        collection = _collection(folder)
        group = totals.collections.setdefault(collection, [0, 0, 0])
        for photo in sorted(scan.folders[folder], key=lambda p: p.name.lower()):
            key = scan.key(folder, photo)
            keys_there = other.keys.get(folder.lower(), {}).get(photo.name.lower(), ())
            found = other.find(key)
            notes = []
            if key in keys_there:
                result, match = SAME, os.path.join(folder, photo.name)
            elif found:
                result, match = moved, other.path(found[0], photo)
                if not by_contents:
                    notes.append("Possible match, check it")
                if len(totals.moved_examples) < MOST_EXAMPLES:
                    totals.moved_examples.append(
                        (os.path.join(folder, photo.name), match))
            elif not scan.was_read(folder, photo):
                result, match = UNREAD, None
            else:
                result, match = changed if keys_there else ONLY.format(letter), None
            missing = result != SAME if match_by == "path" else match is None
            copies = len(own.find(key))
            if photo.size == 0:
                notes.append("Empty file")
                totals.empty += 1
            year = find_year(folder, photo.name, latest)

            totals.results[result] += 1
            totals.kinds[_kind(photo.name)] += 1
            totals.bytes += photo.size
            totals.years[year] += 1
            group[0] += 1
            group[1] += missing
            group[2] += photo.size
            writer.writerow([
                letter, "Yes" if missing else "No", result, compare.display(collection),
                compare.display(folder), compare.display(photo.name), photo.size, year, copies,
                compare.display(os.path.join(scan.full_path(folder), photo.name)),
                "" if match is None else
                compare.display(os.path.join(other.scan.root, match)),
                "; ".join(notes)])

    for (_, size), places in own.places.items():
        if isinstance(places, list) and size:
            extra = len(places) - 1
            totals.duplicated += 1
            totals.extra_copies += extra
            totals.extra_bytes += extra * size
            places = tuple(sorted({_place(own.folder(place)) for place in places}))
            count = totals.duplicate_places.setdefault(places, [0, 0])
            count[0] += extra
            count[1] += extra * size
    return totals


def write_csv(path, result, check):
    """Write every file in both folders. Returns the totals for A and for B."""
    index_a = _Index(result.scan_a, check)
    index_b = _Index(result.scan_b, check)
    # utf-8-sig is what makes Excel show accented letters correctly.
    with open(path, "w", encoding="utf-8-sig", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(CSV_COLUMNS)
        return (
            _write_side("A", index_a, index_b, result.match_by, writer, check),
            _write_side("B", index_b, index_a, result.match_by, writer, check))


# --------------------------------------------------------------------- the PDF

def _gb(size):
    gb = size / 1e9
    return "{:,.1f}".format(gb) if gb >= 0.1 or not size else "{:.4f}".format(gb)


def _folder_name(scan):
    return compare.display(os.path.basename(scan.root) or scan.root)


def _and_more(pdf, shown, total, what):
    if total > shown:
        pdf.paragraph("Showing {:,} of {:,} {}. They are all in {}.".format(
            shown, total, what, CSV_NAME))


def write_pdf(path, result, totals, today):
    scans = (result.scan_a, result.scan_b)
    sides = list(zip("AB", scans, totals))
    names = ["{}: {}".format(letter, _folder_name(scan)) for letter, scan, _ in sides]
    words = result.word + "s"
    pdf = Pdf("Folder comparison")
    section = iter(range(1, 20))

    def heading(text):
        pdf.heading("{}. {}".format(next(section), text))

    pdf.heading("Folder comparison", size=18)
    pdf.y -= 2
    pdf.paragraph("Report date: {} {:%B %Y}".format(today.day, today), after=0)
    for letter, scan, _ in sides:
        pdf.paragraph("Folder {}: {}".format(letter, compare.display(scan.root)), after=0)
    pdf.paragraph(compare.settings_line(result))

    heading("Result")
    for sentence in compare.plain_sentences(result):
        pdf.paragraph(sentence, bold=True, after=0)
    pdf.y -= 4
    by_contents = result.match_by == "contents"
    if by_contents:
        moved = RENAMED
        rows = [["In both folders (same subfolder and name, identical contents)", SAME],
                ["Identical contents, in a different subfolder or with a different name", RENAMED],
                ["In the same place in both folders, but different contents", CHANGED]]
        if any(t.results[UNREAD] for t in totals):
            rows.append(["Contents could not be checked", UNREAD])
    else:
        moved = MOVED
        rows = [["In both folders (same subfolder, name and size)", SAME],
                ["Possible match in a different subfolder (same name and size)", MOVED],
                ["In the same place in both folders, but a different size", RESIZED]]
    pdf.table(
        ["Result"] + names,
        [[label] + ["{:,}".format(t.results[key]) for t in totals] for label, key in rows] +
        [["Only in this folder"] + ["{:,}".format(t.results[ONLY.format(letter)])
                                    for letter, _, t in sides]],
        [5, -2.5, -2.5])
    if totals[0].moved_examples:
        pdf.paragraph("Identical files stored in a different place or under another name:"
                      if by_contents else "Possible matches to check:", bold=True, after=2)
        pdf.table(["In A", "In B"],
                  [[_show(here), _show(there)] for here, there in totals[0].moved_examples],
                  [1, 1])
        _and_more(pdf, len(totals[0].moved_examples), totals[0].results[moved],
                  "matches like this in A" if by_contents else "possible matches in A")

    heading("Totals")
    rows = [["All " + words] + ["{:,}".format(s.count) for s in scans]]
    if result.file_type in ("both", "all"):
        for kind in ("Photos", "Sound recordings", "Other files"):
            if any(t.kinds[kind] for t in totals):
                rows.append([kind] + ["{:,}".format(t.kinds[kind]) for t in totals])
    rows += [["Total size (GB)"] + [_gb(t.bytes) for t in totals],
             ["Empty files (0 bytes)"] + ["{:,}".format(t.empty) for t in totals]]
    pdf.table([""] + names, rows, [4, -3, -3])

    heading("What is in each folder")
    pdf.paragraph('A collection is a folder at the top level of Folder A or B. "Missing" '
                  "counts the {} that were not found in the other folder.".format(words), after=2)
    rows = []
    for letter, _, t in sides:
        for name in sorted(t.collections, key=str.lower)[:MOST_COLLECTIONS]:
            files, missing, size = t.collections[name]
            rows.append([letter, _show(name), "{:,}".format(files), "{:,}".format(missing),
                         _gb(size)])
    pdf.table(["Folder", "Collection", words.capitalize(), "Missing", "Size (GB)"], rows,
              [1, 5, -1.6, -1.4, -1.5])
    for letter, _, t in sides:
        _and_more(pdf, MOST_COLLECTIONS, len(t.collections), "collections in " + letter)

    years = sorted({year for t in totals for year in t.years if year})
    if years:
        heading("{} by year".format(words.capitalize()))
        pdf.paragraph("The year is read from file and folder names, so treat it as a guide. "
                      "Duplicate copies are included in the counts.", after=2)
        pdf.table(["Year"] + names,
                  [[year or "Unknown"] + ["{:,}".format(t.years[year]) for t in totals]
                   for year in years + ([""] if any(t.years[""] for t in totals) else [])] +
                  [["Total"] + ["{:,}".format(s.count) for s in scans]],
                  [2, -4, -4], total_row=True)

    heading("{} inside each folder".format(
        "Duplicates" if by_contents else "Likely duplicates"))
    pdf.paragraph('{} with {} stored more than once in the same main '
                  'folder. "Extra copies" leaves out one copy of each. Empty files are not '
                  "counted.".format(words.capitalize(), "identical contents" if by_contents
                                    else "the same name and size"), after=2)
    pdf.table(["Folder", "Duplicated " + words, "Extra copies", "Extra space (GB)"],
              [[name, "{:,}".format(t.duplicated), "{:,}".format(t.extra_copies),
                _gb(t.extra_bytes)] for name, t in zip(names, totals)],
              [4, -2.2, -1.7, -2])
    for letter, _, t in sides:
        if not t.duplicate_places:
            continue
        pdf.paragraph("Folder {}: where the most duplicated space is".format(letter),
                      bold=True, after=2)
        most = sorted(t.duplicate_places.items(), key=lambda item: (-item[1][1], item[0]))
        rows = []
        for places, (copies, size) in most[:MOST_PLACES]:
            text = " + ".join(_show(place) for place in places[:3])
            if len(places) > 3:
                text += " + {:,} more".format(len(places) - 3)
            elif len(places) == 1:
                text += " (within itself)"
            rows.append([text, "{:,}".format(copies), _gb(size)])
        pdf.table(["Found in", "Extra copies", "GB"], rows, [7, -1.5, -1.2])

    if result.skipped:
        heading("Skipped")
        pdf.paragraph("These could not be read or were not compared, so the results may be "
                      "incomplete.", after=2)
        pdf.table(["File or folder", "Why"],
                  [[compare.display(s.path), s.reason] for s in result.skipped[:MOST_SKIPPED]],
                  [3, 2])
        if len(result.skipped) > MOST_SKIPPED:
            pdf.paragraph("Showing {:,} of {:,}. They are all in the Skipped tab in Folder "
                          "Compare.".format(MOST_SKIPPED, len(result.skipped)))

    heading("How to read this report")
    if by_contents:
        pdf.bullet("Files were matched by a fingerprint (hash) of their contents, so files that "
                   "match are identical, whatever their names are.")
        pdf.bullet("Empty files have no contents to compare, so they were matched by name.")
        pdf.bullet("A file that was edited or converted, even slightly, will not be recognised "
                   "as a match.")
    else:
        pdf.bullet("Only names, locations and sizes were compared. The files were not opened.")
        pdf.bullet("Cameras and recorders reuse names such as RCNX0001.JPG and STE-001.wav, so "
                   "the same name alone does not mean the same file.")
        if result.file_type != "photos":
            pdf.bullet("Recorders on the same schedule can make different recordings with the "
                       "same name and size.")
        pdf.bullet("A file that was renamed, edited or converted will not be recognised as a "
                   "match.")
    pdf.bullet("Do not delete anything based on this report alone. {} checks the file "
               "contents again before deleting.".format(R_NAME))
    pdf.bullet("Every file is listed in {}. Filter its columns to find specific files.".format(
        CSV_NAME))
    pdf.save(path)


# ---------------------------------------------------------------- the R script

def r_text(text):
    """Write text as an R string. Accents become codes, so any version of R reads them."""
    out = []
    for character in compare.display(text):
        if character in '"\\':
            out.append("\\" + character)
        elif " " <= character <= "~":
            out.append(character)
        else:
            out.append("\\U{:08X}".format(ord(character)))
    return '"' + "".join(out) + '"'


def r_path(path):
    return r_text(path.replace("\\", "/") if os.name == "nt" else path)


def write_r(path, result, csv_path):
    overlap = compare.overlap_warning(result.scan_a.root, result.scan_b.root)
    with open(R_TEMPLATE, encoding="utf-8") as file:
        code = file.read()
    for mark, value in (("@FOLDER_A@", r_path(result.scan_a.root)),
                        ("@FOLDER_B@", r_path(result.scan_b.root)),
                        ("@FILE_LIST@", r_path(csv_path)),
                        ("@FILE_COUNT@", str(result.scan_a.count + result.scan_b.count)),
                        ("@OVERLAP@", "TRUE" if overlap else "FALSE")):
        code = code.replace(mark, value, 1)
    with open(path, "w", encoding="utf-8") as file:
        file.write(code)


# ------------------------------------------------------------------ saving it all

def save_all(result, parent, cancelled=lambda: False, now=None):
    """Save the three files in a new folder inside parent, and return its path."""
    for letter, scan in (("A", result.scan_a), ("B", result.scan_b)):
        if compare.is_inside_or_same(parent, scan.root):
            raise CannotSave(
                "That place is inside Folder {}, and Folder Compare never saves anything in "
                "the folders it compares. Please choose somewhere else.".format(letter))

    def check():
        if cancelled():
            raise compare.Cancelled()

    now = now or datetime.datetime.now()
    name = "Folder Compare {:%Y-%m-%d %H.%M.%S}".format(now)
    folder = os.path.join(parent, name)
    number = 1
    while True:
        try:
            os.mkdir(folder)
            break
        except FileExistsError:
            number += 1
            folder = os.path.join(parent, "{} ({})".format(name, number))

    pdf_path, csv_path, r_file = (os.path.join(folder, n) for n in (PDF_NAME, CSV_NAME, R_NAME))
    try:
        totals = write_csv(csv_path, result, check)
        check()
        write_pdf(pdf_path, result, totals, now.date())
        write_r(r_file, result, csv_path)
    except BaseException:
        # Don't leave a half-finished report behind. These are only our own new files.
        for path in (pdf_path, csv_path, r_file):
            if os.path.exists(path):
                os.remove(path)
        os.rmdir(folder)
        raise
    return folder
