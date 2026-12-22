"""The comparing logic for Folder Compare. The window is in folder_compare.py.

This file only ever lists folders. It never opens, changes, moves or deletes
anything: the only information it uses is each file's name and size.
"""

import os
import stat
from collections import Counter, namedtuple

FileType = namedtuple("FileType", "label extensions word looked_at")
# In the code below, "photo" means any file of the chosen type.
FILE_TYPES = {
    "photos": FileType("Photos", (".jpg", ".jpeg", ".png"), "photo",
                       ".jpg, .jpeg and .png files"),
    "sound": FileType("Sound (.wav)", (".wav",), "recording", ".wav files"),
    "both": FileType("Photos and sound", (".jpg", ".jpeg", ".png", ".wav"), "file",
                     ".jpg, .jpeg, .png and .wav files"),
    "all": FileType("All files", None, "file", "all files"),
}
PHOTO_EXTENSIONS = FILE_TYPES["photos"].extensions
DUPLICATE_MINIMUM = 10

NOT_PROOF_NOTE = (
    "Files are matched by name and size. That is strong evidence, but not proof, "
    "that two files are identical. Cameras reuse names like RCNX0001.JPG."
)
SOUND_NOTE = (
    "Take care with sound: recorders on the same schedule can make different recordings "
    "with the same name and size. \"Same folder path\" is the safer choice for .wav files."
)

_CHECK_EVERY = 1000  # files between progress updates and cancel checks

Photo = namedtuple("Photo", "name size")
Skipped = namedtuple("Skipped", "path reason")
# A folder that has at least one missing photo. "total" counts the photos
# directly inside it, not those in its subfolders.
FolderMissing = namedtuple("FolderMissing", "folder missing total")
DuplicatePair = namedtuple("DuplicatePair", "folder_1 folder_2 shared total_1 total_2")


class Cancelled(Exception):
    """The user pressed Cancel."""


class FolderUnreadable(Exception):
    """One of the two chosen folders could not be opened at all."""


class Scan:
    """What was found under one chosen folder.

    folders maps each subfolder's path, relative to root ("" for root itself),
    to the list of photos directly inside it. Folders with no photos are left out.
    """

    def __init__(self, root):
        self.root = root
        self.folders = {}
        self.count = 0
        self.skipped = []

    def full_path(self, folder):
        return os.path.join(self.root, folder) if folder else self.root


class Side:
    """The photos in one chosen folder that are missing from the other."""

    def __init__(self, folders, matched_folders):
        self.folders = folders
        self.matched_folders = matched_folders
        self.count = sum(len(f.missing) for f in folders)


class Comparison:
    def __init__(self, scan_a, scan_b, same_path, file_type,
                 missing_from_b, missing_from_a, duplicates_a, duplicates_b):
        self.scan_a = scan_a
        self.scan_b = scan_b
        self.same_path = same_path
        self.file_type = file_type
        self.word = FILE_TYPES[file_type].word
        self.missing_from_b = missing_from_b
        self.missing_from_a = missing_from_a
        self.duplicates_a = duplicates_a
        self.duplicates_b = duplicates_b

    @property
    def skipped(self):
        return self.scan_a.skipped + self.scan_b.skipped


# ---------------------------------------------------------------- scanning

def _never():
    return False


def _ignore(count):
    pass


def windows_long_path(path):
    """Windows needs a special prefix to list folders with very long paths."""
    if len(path) < 240 or path.startswith("\\\\?\\"):
        return path
    if path.startswith("\\\\"):
        return "\\\\?\\UNC\\" + path[2:]
    return "\\\\?\\" + path


def _is_link(entry):
    if entry.is_symlink():
        return True
    if os.name != "nt":
        return False
    # A Windows "junction" is a folder that is really a pointer to another one.
    # OneDrive folders have a different tag, so they are scanned as normal.
    tag = getattr(entry.stat(follow_symlinks=False), "st_reparse_tag", 0)
    return tag == getattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", 0xA0000003)


def _reason(error):
    return error.strerror or str(error) or type(error).__name__


def scan_folder(root, extensions=PHOTO_EXTENSIONS, progress=_ignore, cancelled=_never):
    """List every photo under root. Use extensions=None for all files.

    Anything that can't be read is added to the result's skipped list.
    """
    scan = Scan(root)
    to_do = [""]
    seen = 0
    while to_do:
        if cancelled():
            raise Cancelled()
        folder = to_do.pop()
        full = scan.full_path(folder)
        listing = windows_long_path(full) if os.name == "nt" else full
        photos = []
        try:
            entries = os.scandir(listing)
        except OSError as error:
            if not folder:
                raise FolderUnreadable(_reason(error)) from error
            scan.skipped.append(Skipped(full, _reason(error)))
            continue
        with entries:
            while True:
                try:
                    entry = next(entries)
                except StopIteration:
                    break
                except OSError as error:
                    scan.skipped.append(
                        Skipped(full, "Only partly read: " + _reason(error)))
                    break

                seen += 1
                if seen % _CHECK_EVERY == 0:
                    if cancelled():
                        raise Cancelled()
                    progress(scan.count + len(photos))

                name = entry.name
                wanted = extensions is None or name.lower().endswith(extensions)
                try:
                    if _is_link(entry):
                        # Following links could loop forever or count photos twice.
                        if wanted or entry.is_dir():
                            scan.skipped.append(Skipped(
                                os.path.join(full, name),
                                "Shortcut link to another place, not followed"))
                    elif entry.is_dir(follow_symlinks=False):
                        if name.upper() == "$RECYCLE.BIN":
                            scan.skipped.append(Skipped(
                                os.path.join(full, name),
                                "Recycle Bin, not compared"))
                        else:
                            to_do.append(os.path.join(folder, name))
                    elif wanted:
                        size = entry.stat(follow_symlinks=False).st_size
                        photos.append(Photo(name, size))
                except OSError as error:
                    scan.skipped.append(
                        Skipped(os.path.join(full, name), _reason(error)))
        if photos:
            scan.folders[folder] = photos
            scan.count += len(photos)
        progress(scan.count)
    return scan


# --------------------------------------------------------------- comparing

def _key(photo):
    return (photo.name.lower(), photo.size)


def _find_missing(here, there, same_path, cancelled):
    """Find the photos in one scan that have no match in the other."""
    everything = set()
    by_folder = {}
    for folder, photos in there.folders.items():
        if cancelled():
            raise Cancelled()
        if same_path:
            by_folder.setdefault(folder.lower(), set()).update(map(_key, photos))
        else:
            everything.update(map(_key, photos))

    results = []
    matched = 0
    for folder, photos in here.folders.items():
        if cancelled():
            raise Cancelled()
        found = by_folder.get(folder.lower(), ()) if same_path else everything
        missing = [photo for photo in photos if _key(photo) not in found]
        if missing:
            missing.sort(key=_key)
            results.append(FolderMissing(folder, missing, len(photos)))
        else:
            matched += 1
    results.sort(key=lambda result: result.folder.lower())
    return Side(results, matched)


def find_duplicate_folders(scan, minimum=DUPLICATE_MINIMUM, cancelled=_never):
    """Find pairs of folders in one scan that share many of the same photos."""
    folders = list(scan.folders)

    # For each photo, note the one folder it is in, or a list if it is in several.
    where = {}
    for number, folder in enumerate(folders):
        if cancelled():
            raise Cancelled()
        for key in set(map(_key, scan.folders[folder])):
            first = where.setdefault(key, number)
            if isinstance(first, list):
                first.append(number)
            elif first != number:
                where[key] = [first, number]

    shared_by_folder = {}
    for numbers in where.values():
        if isinstance(numbers, list):
            for number in numbers:
                shared_by_folder.setdefault(number, []).append(numbers)
    del where
    # A folder with fewer shared photos than the minimum can't be in any pair.
    candidates = {number: lists for number, lists in shared_by_folder.items()
                  if len(lists) >= minimum}

    pairs = []
    for number, lists in candidates.items():
        if cancelled():
            raise Cancelled()
        counts = Counter()
        for numbers in lists:
            counts.update(numbers)
        for other, shared in counts.items():
            if other > number and shared >= minimum:
                one, two = sorted((folders[number], folders[other]), key=str.lower)
                pairs.append(DuplicatePair(
                    one, two, shared, len(scan.folders[one]), len(scan.folders[two])))
    pairs.sort(key=lambda pair: (-pair.shared, pair.folder_1.lower(), pair.folder_2.lower()))
    return pairs


def compare_scans(scan_a, scan_b, same_path=False, file_type="photos", cancelled=_never):
    return Comparison(
        scan_a, scan_b, same_path, file_type,
        _find_missing(scan_a, scan_b, same_path, cancelled),
        _find_missing(scan_b, scan_a, same_path, cancelled),
        find_duplicate_folders(scan_a, cancelled=cancelled),
        find_duplicate_folders(scan_b, cancelled=cancelled),
    )


# --------------------------------------------------- checking the two folders

def _network_share(drive):
    """Ask Windows where a drive letter really points: "M:" gives "\\\\server\\share"."""
    import ctypes
    size = ctypes.c_ulong(1024)
    share = ctypes.create_unicode_buffer(size.value)
    failed = ctypes.windll.mpr.WNetGetConnectionW(
        ctypes.c_wchar_p(drive), share, ctypes.byref(size))
    return "" if failed else share.value


def full_network_path(path):
    """Swap a network drive's letter for its full address.

    A letter like M: can mean different places on different computers, so the full
    address is clearer in a report. Other paths are returned as they are.
    """
    if os.name != "nt" or path[1:3] != ":\\":
        return path
    share = _network_share(path[:2])
    if not share:
        return path  # a drive in or plugged into this computer
    full = os.path.join(share, path[3:])
    # Now and then only the letter works, for example with a different sign-in.
    return full if os.path.isdir(full) else path


def is_inside_or_same(path, folder):
    """True if path is folder, or is somewhere inside it."""
    path = os.path.realpath(path)
    folder = os.path.realpath(folder)
    while True:
        if os.path.normcase(path) == os.path.normcase(folder):
            return True
        try:
            if os.path.samefile(path, folder):
                return True
        except OSError:
            pass
        parent = os.path.dirname(path)
        if parent == path:
            return False
        path = parent


def overlap_warning(folder_a, folder_b):
    """Return a warning if the two folders overlap, or None if they are separate."""
    a_in_b = is_inside_or_same(folder_a, folder_b)
    b_in_a = is_inside_or_same(folder_b, folder_a)
    if a_in_b and b_in_a:
        return ("Folder A and Folder B are the same folder, so every file will match "
                "itself.")
    if a_in_b:
        return ("Folder A is inside Folder B, so every file in A will also be counted "
                "as part of B.")
    if b_in_a:
        return ("Folder B is inside Folder A, so every file in B will also be counted "
                "as part of A.")
    return None


# ------------------------------------------------------- describing the results

def plural(count, word):
    return "{:,} {}{}".format(count, word, "" if count == 1 else "s")


def display(text):
    """Make a file name safe to show, even if it has characters that aren't valid."""
    return text.encode("utf-8", "replace").decode("utf-8")


def folder_label(folder):
    return display(folder) if folder else "(directly in the chosen folder)"


def missing_label(result):
    return "{:,} of {:,} missing".format(len(result.missing), result.total)


def _sentence(scan, missing, here, there, word):
    readable = " that could be read" if scan.skipped else ""
    if scan.count == 0:
        return "No {}s{} were found in {}.".format(word, readable, here)
    if missing == 0:
        return "Every {}{} in {} was also found in {}.".format(word, readable, here, there)
    if missing == scan.count:
        return "None of the {}s{} in {} were found in {}.".format(word, readable, here, there)
    return "{:,} of the {}{} in {} {} not found in {}.".format(
        missing, plural(scan.count, word), readable, here,
        "was" if missing == 1 else "were", there)


def plain_sentences(result):
    """Describe the result in words, being honest about anything that was skipped."""
    word = result.word
    sentences = [
        _sentence(result.scan_a, result.missing_from_b.count, "A", "B", word),
        _sentence(result.scan_b, result.missing_from_a.count, "B", "A", word),
    ]
    if result.skipped:
        sentences.append(
            "{} skipped, so these results may be incomplete.".format(
                plural(len(result.skipped), "item") +
                (" was" if len(result.skipped) == 1 else " were")))
    return sentences


def settings_line(result):
    match = ("folder path, file name and size" if result.same_path
             else "file name and size, ignoring folder names")
    return "Matched by {}. Looked at {}.".format(match, FILE_TYPES[result.file_type].looked_at)


def matching_note(file_type):
    """How far the matches can be trusted for this type of file."""
    if file_type in ("sound", "both"):
        return NOT_PROOF_NOTE + "\n" + SOUND_NOTE
    return NOT_PROOF_NOTE


def summary_text(result):
    """The text that the Copy results button puts on the clipboard."""
    word = result.word.capitalize() + "s"
    lines = [
        "Folder Compare results",
        "Folder A: " + display(result.scan_a.root),
        "Folder B: " + display(result.scan_b.root),
        settings_line(result),
        "",
        "{} in A: {:,}".format(word, result.scan_a.count),
        "{} in B: {:,}".format(word, result.scan_b.count),
        "In A but not in B: {:,}".format(result.missing_from_b.count),
        "In B but not in A: {:,}".format(result.missing_from_a.count),
        "",
    ]
    lines += plain_sentences(result)

    for title, side in (("Missing from B (folders in A)", result.missing_from_b),
                        ("Missing from A (folders in B)", result.missing_from_a)):
        lines += ["", title]
        lines += ["  {}: {}".format(folder_label(f.folder), missing_label(f))
                  for f in side.folders]
        lines.append("  Fully matched folders not listed: {:,}".format(side.matched_folders))

    lines += ["", "Possible duplicates (folders sharing {} or more)".format(DUPLICATE_MINIMUM)]
    for letter, pairs in (("A", result.duplicates_a), ("B", result.duplicates_b)):
        lines += ["  In {}: {} and {} share {:,}".format(
            letter, folder_label(p.folder_1), folder_label(p.folder_2), p.shared)
            for p in pairs]
    if not result.duplicates_a and not result.duplicates_b:
        lines.append("  None found")

    if result.skipped:
        lines += ["", "Skipped"]
        lines += ["  {}: {}".format(display(s.path), s.reason) for s in result.skipped]

    lines += ["", matching_note(result.file_type)]
    return "\n".join(lines)
