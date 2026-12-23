"""The comparing logic for Folder Compare. The window is in folder_compare.py.

This file never changes, moves or deletes anything. Normally it only lists folders,
and uses each file's name and size. It reads inside files only when the user chooses
to match by exact contents.
"""

import hashlib
import os
import stat
import threading
from collections import Counter, namedtuple
from concurrent.futures import ThreadPoolExecutor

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

# The ways to decide that two files match, with the label for each.
MATCH_BY = {
    "name": "File name and size, ignoring folder names",
    "path": "Same folder path, file name and size",
    "contents": "Exact contents (slow)",
}

NOT_PROOF_NOTE = (
    "Files are matched by name and size. That is strong evidence, but not proof, "
    "that two files are identical. Cameras reuse names like RCNX0001.JPG."
)
SOUND_NOTE = (
    "Take care with sound: recorders on the same schedule can make different recordings "
    "with the same name and size. \"Same folder path\" or \"Exact contents\" is safer for .wav files."
)
CONTENTS_NOTE = (
    "Exact contents reads files as well as listing them, so it can take hours on large or "
    "network folders. Files match only if everything inside them is identical, whatever "
    "their names are."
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


class _CannotRead(Exception):
    """One file's contents could not be checked."""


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
        self.contents = None  # {folder: {name: fingerprint}} once contents are read

    def key(self, folder, photo):
        """Two photos match if their keys are equal. The second part is always the size."""
        if self.contents is None or photo.size == 0:
            return (photo.name.lower(), photo.size)
        fingerprint = self.contents[folder][photo.name]
        if fingerprint is None:  # not read, so it can only ever match itself
            fingerprint = (self.root, folder, photo.name)
        return (fingerprint, photo.size)

    def was_read(self, folder, photo):
        return (self.contents is None or photo.size == 0
                or self.contents[folder][photo.name] is not None)

    def full_path(self, folder):
        return os.path.join(self.root, folder) if folder else self.root


class Side:
    """The photos in one chosen folder that are missing from the other."""

    def __init__(self, folders, matched_folders):
        self.folders = folders
        self.matched_folders = matched_folders
        self.count = sum(len(f.missing) for f in folders)


class Comparison:
    def __init__(self, scan_a, scan_b, match_by, file_type,
                 missing_from_b, missing_from_a, duplicates_a, duplicates_b):
        self.scan_a = scan_a
        self.scan_b = scan_b
        self.match_by = match_by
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


# -------------------------------------------------------- reading the contents

QUICK_BYTES = 64 * 1024
_BLOCK = 4 * 1024 * 1024
# OneDrive and similar "online-only" files: opening one would download it.
_ONLINE_ONLY = 0x1000 | 0x40000 | 0x400000


def _fingerprint(path, size, most, count_bytes, cancelled):
    """Hash a file, or just its first part if it is longer than most bytes."""
    if os.name == "nt":
        path = windows_long_path(path)
    try:
        if getattr(os.stat(path), "st_file_attributes", 0) & _ONLINE_ONLY:
            raise _CannotRead("Online only, so its contents were not checked. "
                              "Checking them would have downloaded it")
        total = 0
        digest = hashlib.blake2b(digest_size=16)
        with open(path, "rb", buffering=0) as file:
            while total < most:
                if cancelled():
                    raise Cancelled()
                block = file.read(min(_BLOCK, most - total))
                if not block:
                    break
                digest.update(block)
                total += len(block)
                count_bytes(len(block))
    except OSError as error:
        raise _CannotRead("Contents could not be checked: " + _reason(error)) from error
    if total != min(size, most):
        raise _CannotRead("Contents could not be checked: the file changed during the "
                          "comparison")
    return digest.digest()


def read_contents(scan_a, scan_b, progress=lambda *numbers: None, cancelled=_never):
    """Give every photo a fingerprint of its contents (a BLAKE2 hash).

    Only identical files have the same fingerprint. To save time:
      - a file whose size is unique can't match anything, so it isn't opened
      - step 1 reads just the start of the others, which is enough to tell most apart
      - step 2 reads the whole of any that still look the same

    progress is called with: step, files done, files to do, bytes done, bytes to do.
    """
    sizes = Counter()
    for scan in (scan_a, scan_b):
        for photos in scan.folders.values():
            sizes.update(photo.size for photo in photos)

    waiting = []
    for scan in (scan_a, scan_b):
        scan.contents = {}
        for folder, photos in scan.folders.items():
            if cancelled():
                raise Cancelled()
            known = scan.contents[folder] = {}
            for photo in photos:
                known[photo.name] = b"unique size"
                if photo.size and sizes[photo.size] > 1:
                    waiting.append((scan, folder, photo))

    lock = threading.Lock()

    def run(step, files, most, workers):
        done_bytes = 0
        all_bytes = sum(min(photo.size, most) for _, _, photo in files)
        done_files = 0

        def count_bytes(number):
            nonlocal done_bytes
            with lock:
                done_bytes += number
                progress(step, done_files, len(files), done_bytes, all_bytes)

        def read(item):
            scan, folder, photo = item
            path = os.path.join(scan.full_path(folder), photo.name)
            try:
                return _fingerprint(path, photo.size, most, count_bytes, cancelled), None
            except _CannotRead as error:
                return None, Skipped(path, str(error))

        progress(step, 0, len(files), 0, all_bytes)
        with ThreadPoolExecutor(workers) as pool:
            for start in range(0, len(files), 256):
                some = files[start:start + 256]
                for (scan, folder, photo), (fingerprint, problem) in zip(
                        some, pool.map(read, some)):
                    scan.contents[folder][photo.name] = fingerprint
                    if problem:
                        scan.skipped.append(problem)
                    done_files += 1

    # Many small reads go faster side by side. Long ones don't, on an ordinary drive.
    run(1, waiting, QUICK_BYTES, 8)
    alike = Counter(scan.key(folder, photo) for scan, folder, photo in waiting)
    run(2, [(scan, folder, photo) for scan, folder, photo in waiting
            if photo.size > QUICK_BYTES and alike[scan.key(folder, photo)] > 1],
        float("inf"), 2)


# --------------------------------------------------------------- comparing

def _find_missing(here, there, match_by, cancelled):
    """Find the photos in one scan that have no match in the other."""
    same_path = match_by == "path"
    everything = set()
    by_folder = {}
    for folder, photos in there.folders.items():
        if cancelled():
            raise Cancelled()
        keys = (there.key(folder, photo) for photo in photos)
        if same_path:
            by_folder.setdefault(folder.lower(), set()).update(keys)
        else:
            everything.update(keys)

    results = []
    matched = 0
    for folder, photos in here.folders.items():
        if cancelled():
            raise Cancelled()
        found = by_folder.get(folder.lower(), ()) if same_path else everything
        missing = [photo for photo in photos if here.key(folder, photo) not in found]
        if missing:
            missing.sort(key=lambda photo: (photo.name.lower(), photo.size))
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
        for key in {scan.key(folder, photo) for photo in scan.folders[folder]}:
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


def compare_scans(scan_a, scan_b, match_by="name", file_type="photos", cancelled=_never):
    """Compare two scans. To match by contents, call read_contents on them first."""
    if (match_by == "contents") != (scan_a.contents is not None):
        raise ValueError("read_contents goes with matching by contents, and only with that")
    return Comparison(
        scan_a, scan_b, match_by, file_type,
        _find_missing(scan_a, scan_b, match_by, cancelled),
        _find_missing(scan_b, scan_a, match_by, cancelled),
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
    match = {"name": "file name and size, ignoring folder names",
             "path": "folder path, file name and size",
             "contents": "exact contents, ignoring file and folder names"}[result.match_by]
    return "Matched by {}. Looked at {}.".format(match, FILE_TYPES[result.file_type].looked_at)


def matching_note(file_type, match_by):
    """How far the matches can be trusted for this type of file."""
    if match_by == "contents":
        return CONTENTS_NOTE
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

    lines += ["", matching_note(result.file_type, result.match_by)]
    return "\n".join(lines)
