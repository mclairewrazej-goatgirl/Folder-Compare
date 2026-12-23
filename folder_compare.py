"""Folder Compare: the window. The comparing itself is in compare.py."""

import sys

# Don't let Python save its own cache files next to the program.
sys.dont_write_bytecode = True

import json
import os
import subprocess
import threading
import tkinter as tk
from tkinter import filedialog, font, messagebox, ttk

import compare
import report

APP_NAME = "Folder Compare"
ROWS_AT_A_TIME = 500

# Colours
FOREST = "#23493a"      # header and main button
FOREST_DARK = "#18352a"
FOREST_PALE = "#dce8df"  # selected rows
PAGE = "#f4f2ec"
CARD = "#ffffff"
STRIPE = "#f8f7f3"
LINE = "#d9d5ca"
INK = "#26302b"
QUIET = "#5d665f"
GOOD = "#2c6e49"
ATTENTION = "#a8480f"   # something is missing


# ------------------------------------------------------ remembering the folders

def settings_file():
    base = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, APP_NAME, "settings.json")


def load_settings():
    try:
        with open(settings_file(), encoding="utf-8") as file:
            settings = json.load(file)
        return str(settings.get("folder_a", "")), str(settings.get("folder_b", ""))
    except (OSError, ValueError, AttributeError):
        return "", ""


def save_settings(folder_a, folder_b):
    path = settings_file()
    # If someone compares their whole user profile, the settings file would be
    # inside a compared folder, and nothing may be written there.
    if any(compare.is_inside_or_same(path, folder) for folder in (folder_a, folder_b)):
        return
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as file:
            json.dump({"folder_a": folder_a, "folder_b": folder_b}, file)
    except OSError:
        pass  # Not being able to remember the folders shouldn't stop a comparison.


def clean_path(text):
    """Tidy a typed or pasted path. Windows' "Copy as path" adds quote marks."""
    text = text.strip().strip('"').strip()
    if len(text) == 2 and text[1] == ":":
        text += os.sep  # "D:" on its own doesn't mean the top of the D drive
    return os.path.abspath(text) if text else ""


def copy_text(root, text):
    """Put text on the clipboard, and keep it there after this program closes."""
    if os.name == "nt":
        # Text copied by tkinter vanishes from the Windows clipboard when the
        # window closes, so use Windows' own copying tool instead. It is given
        # utf-16-le because plain utf-16 adds an invisible character at the start.
        clip = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "clip.exe")
        try:
            subprocess.run([clip], input=text.encode("utf-16-le"), check=True, timeout=30,
                           creationflags=subprocess.CREATE_NO_WINDOW)
            return
        except (OSError, subprocess.SubprocessError):
            pass
    root.clipboard_clear()
    root.clipboard_append(text)
    root.update_idletasks()


# ------------------------------------------------------------ background work

class Job(threading.Thread):
    """Runs one comparison in the background so the window never freezes."""

    def __init__(self, folder_a, folder_b, match_by, file_type):
        super().__init__(daemon=True)
        self.folder_a = folder_a
        self.folder_b = folder_b
        self.match_by = match_by
        self.file_type = file_type
        self.stop = threading.Event()
        self.stage = "Starting"
        self.count = 0
        self.reading = (1, 0, 0, 0, 0)  # what compare.read_contents reports
        self.result = None
        self.error = None

    def _progress(self, count):
        self.count = count

    def _read_progress(self, *numbers):
        self.reading = numbers

    def _scan(self, letter, folder):
        self.count = 0
        self.stage = "Scanning Folder " + letter
        extensions = compare.FILE_TYPES[self.file_type].extensions
        try:
            return compare.scan_folder(folder, extensions, self._progress, self.stop.is_set)
        except compare.FolderUnreadable as error:
            self.error = "Folder {} could not be opened.\n\n{}\n\n{}".format(
                letter, compare.display(folder), error)
            raise

    def run(self):
        try:
            scan_a = self._scan("A", self.folder_a)
            scan_b = self._scan("B", self.folder_b)
            if self.match_by == "contents":
                self.stage = "Reading"
                compare.read_contents(scan_a, scan_b, self._read_progress, self.stop.is_set)
            self.stage = "Comparing"
            self.result = compare.compare_scans(
                scan_a, scan_b, self.match_by, self.file_type, self.stop.is_set)
        except (compare.Cancelled, compare.FolderUnreadable):
            pass
        except MemoryError:
            self.error = "This computer ran out of memory. Try comparing smaller folders."
        except Exception as error:
            self.error = "Something went wrong, so there are no results.\n\n{}: {}".format(
                type(error).__name__, error)


class SaveJob(threading.Thread):
    """Saves the report, CSV and R script in the background."""

    def __init__(self, result, parent):
        super().__init__(daemon=True)
        self.result = result
        self.parent = parent
        self.stop = threading.Event()
        self.folder = None
        self.error = None

    def run(self):
        try:
            self.folder = report.save_all(self.result, self.parent, self.stop.is_set)
        except compare.Cancelled:
            pass
        except report.CannotSave as error:
            self.error = str(error)
        except MemoryError:
            self.error = "This computer ran out of memory, so nothing was saved."
        except Exception as error:
            self.error = "The report could not be saved.\n\n{}: {}".format(
                type(error).__name__, error)


# ------------------------------------------------------------------ the window

def px(widget, size):
    """Convert a size to pixels, so spacing looks right on high-resolution screens."""
    return round(size * max(1.0, widget.winfo_fpixels("1i") / 96))


def card(parent):
    """A white box with a thin outline."""
    return tk.Frame(parent, background=CARD, highlightthickness=1,
                    highlightbackground=LINE, highlightcolor=LINE)


class Table(tk.Frame):
    """A list with columns and scrollbars. Long lists are filled in a bit at a time."""

    def __init__(self, parent, columns):
        super().__init__(parent, background=CARD, highlightthickness=1,
                         highlightbackground=LINE, highlightcolor=LINE)
        names = [name for name, width, stretch in columns]
        self.tree = ttk.Treeview(self, columns=names, show="headings",
                                 height=4, selectmode="browse")
        for name, width, stretch in columns:
            self.tree.heading(name, text=name, anchor="w")
            self.tree.column(name, width=px(self, width), minwidth=px(self, 60),
                             stretch=stretch, anchor="w")
        self.tree.tag_configure("stripe", background=STRIPE)
        down = ttk.Scrollbar(self, orient="vertical", command=self.tree.yview)
        across = ttk.Scrollbar(self, orient="horizontal", command=self.tree.xview)
        self.tree.configure(
            yscrollcommand=lambda first, last: self._scrolled(down, first, last),
            xscrollcommand=lambda first, last: self._scrolled(across, first, last))
        self.tree.grid(row=0, column=0, sticky="nsew")
        down.grid(row=0, column=1, sticky="ns")
        across.grid(row=1, column=0, sticky="ew")
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)
        self.items = {}
        self._waiting = None

    @staticmethod
    def _scrolled(bar, first, last):
        """Move a scrollbar, hiding it when everything already fits."""
        if float(first) <= 0 and float(last) >= 1:
            bar.grid_remove()
        else:
            bar.grid()
        bar.set(first, last)

    def fill(self, rows):
        """Show rows, which gives (column values, item to remember) pairs."""
        if self._waiting:
            self.after_cancel(self._waiting)
            self._waiting = None
        self.tree.delete(*self.tree.get_children())
        self.items = {}
        self._add_some(iter(rows))

    def _add_some(self, rows):
        self._waiting = None
        for _ in range(ROWS_AT_A_TIME):
            row = next(rows, None)
            if row is None:
                return
            values, item = row
            tags = ("stripe",) if len(self.items) % 2 else ()
            self.items[self.tree.insert("", "end", values=values, tags=tags)] = item
        self._waiting = self.after(5, self._add_some, rows)

    def item_at(self, event):
        return self.items.get(self.tree.identify_row(event.y))

    def selected(self):
        chosen = self.tree.selection()
        return self.items.get(chosen[0]) if chosen else None


class MissingTab(ttk.Frame):
    """Folders with missing photos on the left, and the clicked folder's photos."""

    def __init__(self, parent, open_folder):
        super().__init__(parent, padding=px(parent, 12), style="Card.TFrame")
        self.open_folder = open_folder
        self.scan = None
        panes = ttk.PanedWindow(self, orient="horizontal")
        panes.pack(fill="both", expand=True)

        left = ttk.Frame(panes, style="Card.TFrame", padding=(0, 0, px(self, 6), 0))
        panes.add(left, weight=3)
        self.heading = ttk.Label(left, style="CardQuiet.TLabel")
        self.heading.pack(anchor="w", pady=(0, px(self, 4)))
        self.folders = Table(left, [("Folder", 380, True), ("Missing", 180, False)])
        self.folders.pack(fill="both", expand=True)

        right = ttk.Frame(panes, style="Card.TFrame", padding=(px(self, 6), 0, 0, 0))
        panes.add(right, weight=2)
        self.photos_heading = ttk.Label(right, style="CardQuiet.TLabel")
        self.photos_heading.pack(anchor="w", pady=(0, px(self, 4)))
        self.photos = Table(right, [("Missing file", 230, True), ("Size (bytes)", 110, False)])
        self.photos.pack(fill="both", expand=True)

        self.folders.tree.bind("<<TreeviewSelect>>", self._show_photos)
        self.folders.tree.bind("<Double-1>", self._open)

    def show(self, scan, side, here, word):
        self.scan = scan
        self.heading.configure(text=(
            "{} in {} with missing {}s. Fully matched, not shown: {:,}.").format(
                compare.plural(len(side.folders), "folder"), here, word, side.matched_folders))
        self.photos_heading.configure(
            text="Click a folder to list its {}s. Double-click to open it.".format(word)
            if side.folders else "")
        self.photos.fill(())
        self.folders.fill(
            ((compare.folder_label(f.folder), compare.missing_label(f)), f)
            for f in side.folders)

    def _show_photos(self, event):
        chosen = self.folders.selected()
        if chosen is None:
            return
        name = os.path.basename(chosen.folder)
        self.photos_heading.configure(text="Missing from " + compare.folder_label(name))
        self.photos.fill(((compare.display(photo.name), "{:,}".format(photo.size)), photo)
                         for photo in chosen.missing)

    def _open(self, event):
        chosen = self.folders.item_at(event)
        if chosen is not None:
            self.open_folder(self.scan.full_path(chosen.folder))


class DuplicatesTab(ttk.Frame):
    def __init__(self, parent, open_folder):
        super().__init__(parent, padding=px(parent, 12), style="Card.TFrame")
        self.open_folder = open_folder
        self.heading = ttk.Label(self, style="Card.TLabel")
        self.heading.pack(anchor="w", pady=(0, px(self, 8)))
        self.table = Table(self, [
            ("In", 60, False), ("First folder", 300, True), ("Second folder", 300, True),
            ("Shared", 90, False), ("In first", 90, False), ("In second", 90, False)])
        self.table.pack(fill="both", expand=True)
        self.table.tree.bind("<Double-1>", self._open)

    def show(self, result):
        count = len(result.duplicates_a) + len(result.duplicates_b)
        text = "Pairs of folders in the same place that share {} or more {}s: {:,}.".format(
            compare.DUPLICATE_MINIMUM, result.word, count)
        if count:
            text += "   Double-click a folder name to open it."
        self.heading.configure(text=text)
        self.table.fill(self._rows(result))

    @staticmethod
    def _rows(result):
        for letter, scan, pairs in (("A", result.scan_a, result.duplicates_a),
                                    ("B", result.scan_b, result.duplicates_b)):
            for pair in pairs:
                values = (letter, compare.folder_label(pair.folder_1),
                          compare.folder_label(pair.folder_2), "{:,}".format(pair.shared),
                          "{:,}".format(pair.total_1), "{:,}".format(pair.total_2))
                yield values, (scan, pair)

    def _open(self, event):
        item = self.table.item_at(event)
        if item is None:
            return
        scan, pair = item
        second = self.table.tree.identify_column(event.x) == "#3"
        self.open_folder(scan.full_path(pair.folder_2 if second else pair.folder_1))


class App(ttk.Frame):
    def __init__(self, root):
        super().__init__(root)
        self.root = root
        self.job = None
        self.result = None
        self.save_place = None
        root.title(APP_NAME)
        root.protocol("WM_DELETE_WINDOW", self._close)
        self.pack(fill="both", expand=True)

        folder_a, folder_b = load_settings()
        self.folder_a = tk.StringVar(value=folder_a)
        self.folder_b = tk.StringVar(value=folder_b)
        self.match_by = tk.StringVar(value="name")
        self.file_type = tk.StringVar(value="photos")
        self.headline = tk.StringVar(value="Ready when you are")
        self.status = tk.StringVar(value="Choose two folders above, then press Compare.")
        self.notice = tk.StringVar()

        self._build_header()
        self.page = ttk.Frame(self, padding=(px(self, 20), px(self, 14), px(self, 20), px(self, 12)))
        self.page.pack(fill="both", expand=True)
        self._build_choices()
        # The note goes in before the results so it is never squeezed out of view.
        self.note = ttk.Label(self.page, style="Quiet.TLabel")
        self._show_note()
        self.note.pack(side="bottom", anchor="w", pady=(px(self, 10), 0))
        self._build_message()
        self._build_results()
        self.page.bind("<Configure>", self._rewrap)

    # ---- building the window

    def _build_header(self):
        header = ttk.Frame(self, style="Header.TFrame",
                           padding=(px(self, 20), px(self, 10), px(self, 20), px(self, 12)))
        header.pack(fill="x")
        ttk.Label(header, text=APP_NAME, style="Title.TLabel").pack(side="left")
        ttk.Label(header, style="Subtitle.TLabel",
                  text="Find the files that are missing from each folder. "
                       "Your files are never changed.").pack(
                      side="left", padx=px(self, 16), pady=(px(self, 5), 0))

    def _build_choices(self):
        outline = card(self.page)
        outline.pack(fill="x")
        choices = ttk.Frame(outline, style="Card.TFrame", padding=px(self, 12))
        choices.pack(fill="x")
        choices.columnconfigure(1, weight=1)
        gap = px(self, 3)
        self.controls = []
        for row, (label, variable) in enumerate(
                (("Folder A", self.folder_a), ("Folder B", self.folder_b))):
            ttk.Label(choices, text=label, style="CardBold.TLabel").grid(
                row=row, column=0, sticky="w", pady=gap)
            entry = ttk.Entry(choices, textvariable=variable)
            entry.grid(row=row, column=1, sticky="ew", padx=px(self, 12), pady=gap)
            button = ttk.Button(choices, text="Browse...",
                                command=lambda v=variable, n=label: self._browse(v, n))
            button.grid(row=row, column=2, sticky="ew")
            self.controls += [entry, button]

        for row, label, variable, options in (
                (2, "Match by", self.match_by,
                 [(label, name) for name, label in compare.MATCH_BY.items()]),
                (3, "File types", self.file_type,
                 [(kind.label, name) for name, kind in compare.FILE_TYPES.items()])):
            ttk.Label(choices, text=label, style="CardBold.TLabel").grid(
                row=row, column=0, sticky="w", pady=gap)
            line = ttk.Frame(choices, style="Card.TFrame")
            line.grid(row=row, column=1, columnspan=2, sticky="w", padx=px(self, 12), pady=gap)
            for text, value in options:
                button = ttk.Radiobutton(line, text=text, variable=variable, value=value,
                                         style="Choice.Toolbutton", command=self._show_note)
                button.pack(side="left", padx=(0, px(self, 6)))
                self.controls.append(button)

        actions = ttk.Frame(choices, style="Card.TFrame")
        actions.grid(row=3, column=1, columnspan=2, sticky="e")
        self.compare_button = ttk.Button(actions, text="Compare", command=self.start,
                                         style="Main.TButton")
        self.cancel_button = ttk.Button(actions, text="Cancel", command=self.cancel,
                                        state="disabled")
        self.compare_button.pack(side="left", padx=px(self, 8))
        self.cancel_button.pack(side="left")
        self.controls.append(self.compare_button)

    def _build_message(self):
        """The big message shown whenever there are no results to show."""
        self.message = card(self.page)
        middle = ttk.Frame(self.message, style="Card.TFrame")
        middle.place(relx=0.5, rely=0.45, anchor="center")
        ttk.Label(middle, textvariable=self.headline, style="Headline.TLabel").pack()
        ttk.Label(middle, textvariable=self.status, style="CardQuiet.TLabel").pack(
            pady=(px(self, 6), px(self, 14)))
        self.bar = ttk.Progressbar(middle, mode="indeterminate", length=px(self, 280))
        self.message.pack(fill="both", expand=True, pady=(px(self, 12), 0))

    def _build_results(self):
        self.results = ttk.Frame(self.page)  # shown once there are results
        self.totals = []
        line = ttk.Frame(self.results)
        line.pack(fill="x")
        for column in range(4):
            outline = card(line)
            outline.grid(row=0, column=column, sticky="nsew",
                         padx=(0 if column == 0 else px(self, 10), 0))
            line.columnconfigure(column, weight=1, uniform="totals")
            box = ttk.Frame(outline, style="Card.TFrame",
                            padding=(px(self, 12), px(self, 4), px(self, 12), px(self, 5)))
            box.pack(fill="both", expand=True)
            number = ttk.Label(box, style="Total.TLabel")
            number.pack(side="left")
            caption = ttk.Label(box, style="CardQuiet.TLabel")
            caption.pack(side="left", padx=(px(self, 8), 0), pady=(px(self, 5), 0))
            self.totals.append((number, caption))
        middle = ttk.Frame(self.results)
        middle.pack(fill="x", pady=px(self, 10))
        copying = ttk.Frame(middle)
        copying.pack(side="right", anchor="n")
        buttons = ttk.Frame(copying)
        buttons.pack(anchor="e")
        self.copy_button = ttk.Button(buttons, text="Copy results", command=self.copy,
                                      state="disabled")
        self.copy_button.pack(side="left", padx=(0, px(self, 8)))
        self.save_button = ttk.Button(buttons, text="Save report...", command=self.save,
                                      state="disabled")
        self.save_button.pack(side="left")
        ttk.Label(copying, textvariable=self.notice, style="Good.TLabel").pack(
            anchor="e", pady=(px(self, 4), 0))
        self.sentence = ttk.Label(middle, style="Sentence.TLabel")
        self.sentence.pack(anchor="w")
        self.used = ttk.Label(middle, style="Quiet.TLabel")
        self.used.pack(anchor="w", pady=(px(self, 2), 0))

        self.tabs = ttk.Notebook(self.results)
        self.tabs.pack(fill="both", expand=True)
        self.missing_b = MissingTab(self.tabs, self.open_folder)
        self.missing_a = MissingTab(self.tabs, self.open_folder)
        self.duplicates = DuplicatesTab(self.tabs, self.open_folder)
        self.skipped = Table(self.tabs, [("Skipped file or folder", 560, True),
                                         ("Why", 300, True)])
        self.tabs.add(self.missing_b, text="Missing from B")
        self.tabs.add(self.missing_a, text="Missing from A")
        self.tabs.add(self.duplicates, text="Possible duplicates")
        self.tabs.add(self.skipped, text="Skipped")

    def _show_note(self):
        self.note.configure(text=compare.matching_note(
            self.file_type.get(), self.match_by.get()))

    def _rewrap(self, event):
        self.note.configure(wraplength=event.width - px(self, 50))
        for label in (self.sentence, self.used):  # these share a row with Copy results
            label.configure(wraplength=event.width - px(self, 360))

    # ---- buttons

    def _browse(self, variable, label):
        current = clean_path(variable.get())
        chosen = filedialog.askdirectory(
            parent=self.root, title="Choose " + label, mustexist=True,
            initialdir=current if os.path.isdir(current) else None)
        if chosen:
            variable.set(compare.full_network_path(os.path.normpath(chosen)))

    def start(self):
        if self.job:
            return
        folders = []
        for label, variable in (("Folder A", self.folder_a), ("Folder B", self.folder_b)):
            folder = clean_path(variable.get())
            if not folder:
                messagebox.showwarning(APP_NAME, "Please choose {} first.".format(label))
                return
            if not os.path.isdir(folder):
                messagebox.showwarning(APP_NAME, "{} could not be found:\n\n{}".format(
                    label, folder))
                return
            folder = compare.full_network_path(folder)
            variable.set(folder)
            folders.append(folder)
        warning = compare.overlap_warning(*folders)
        if warning and not messagebox.askokcancel(
                APP_NAME, warning + "\n\nDo you want to compare them anyway?",
                icon="warning", default="cancel"):
            return

        save_settings(*folders)
        self.result = None
        self.results.pack_forget()
        self.headline.set("Starting")
        self.status.set("")
        self.message.pack(fill="both", expand=True, pady=(px(self, 12), 0))
        self._set_running(True)
        self.job = Job(folders[0], folders[1], self.match_by.get(), self.file_type.get())
        self.job.start()
        self._check_job(self.job)

    def cancel(self):
        if not self.job:
            return
        # Don't wait for the background work: a slow network drive could take a
        # while to answer. It stops by itself, and its results are ignored.
        saving = isinstance(self.job, SaveJob)
        self.job.stop.set()
        self.job = None
        self._set_running(False)
        if saving:
            self.notice.set("Cancelled. Nothing was saved.")
            return
        self.headline.set("Cancelled")
        self.status.set("There are no results because the comparison did not finish.")

    def copy(self):
        if self.result:
            copy_text(self.root, compare.summary_text(self.result))
            self.notice.set("Copied. You can now paste the results.")

    def save(self):
        if self.job or not self.result:
            return
        documents = os.path.join(os.path.expanduser("~"), "Documents")
        start = self.save_place or (documents if os.path.isdir(documents) else None)
        chosen = filedialog.askdirectory(
            parent=self.root, title="Choose where to save the report", mustexist=True,
            initialdir=start)
        if not chosen:
            return
        self.save_place = compare.full_network_path(os.path.normpath(chosen))
        self.job = SaveJob(self.result, self.save_place)
        self._set_running(True)
        self.notice.set("Saving...")
        self.job.start()
        self._check_save(self.job)

    def _check_save(self, job):
        if job is not self.job:
            return  # it was cancelled
        if job.is_alive():
            self.after(100, self._check_save, job)
            return
        self.job = None
        self._set_running(False)
        if job.error:
            messagebox.showwarning(APP_NAME, job.error)
            return
        self.notice.set("Saved. The folder is opening.")
        self.open_folder(job.folder)
        if self.result.scan_a.count + self.result.scan_b.count >= report.EXCEL_ROWS:
            messagebox.showinfo(APP_NAME, (
                "The file list has more rows than Excel can show, so Excel will leave some "
                "out. R can read all of it."))

    def open_folder(self, path):
        try:
            if not os.path.isdir(path):
                raise OSError("The folder could not be found.")
            # The slash on the end makes sure Windows opens the folder itself and
            # not a program with the same name.
            os.startfile(os.path.join(path, ""))
        except (OSError, AttributeError) as error:
            messagebox.showwarning(APP_NAME, "This folder could not be opened:\n\n{}\n\n{}".format(
                compare.display(path), error))

    def _close(self):
        if self.job:
            self.job.stop.set()
            if isinstance(self.job, SaveJob):
                self.job.join(5)  # time to clear away the unfinished files
        self.root.destroy()

    # ---- while it runs, and when it finishes

    def _set_running(self, running):
        for control in self.controls:
            control.configure(state="disabled" if running else "normal")
        self.cancel_button.configure(state="normal" if running else "disabled")
        for button in (self.copy_button, self.save_button):
            button.configure(state="normal" if self.result and not running else "disabled")
        self.notice.set("")
        if running:
            self.bar.pack()
            self.bar.start(15)
        else:
            self.bar.stop()
            self.bar.pack_forget()

    def _check_job(self, job):
        if job is not self.job:
            return  # it was cancelled
        if job.is_alive():
            if job.stage == "Comparing":
                self.headline.set("Comparing the two folders")
                self.status.set("Almost done")
            elif job.stage == "Reading":
                step, files, all_files, read, all_bytes = job.reading
                if step == 1:
                    self.headline.set("{:,} of {:,} files checked".format(files, all_files))
                    self.status.set("Step 1 of 2: a quick look at files that are the same size")
                else:
                    self.headline.set("{:,.1f} of {:,.1f} GB read".format(
                        read / 1e9, all_bytes / 1e9))
                    self.status.set("Step 2 of 2: reading likely matches from start to finish. "
                                    "This can take a while.")
            else:
                word = compare.FILE_TYPES[job.file_type].word + "s"
                self.headline.set("{:,} {} so far".format(job.count, word))
                self.status.set(job.stage)
            self.after(100, self._check_job, job)
            return
        self.job = None
        self.result = job.result
        self._set_running(False)
        if job.result:
            self._show(job.result)
        else:
            self.headline.set("No results")
            self.status.set("The comparison could not be finished.")
            messagebox.showerror(APP_NAME, job.error)

    def _show(self, result):
        word = result.word.capitalize() + "s"
        numbers = ((result.scan_a.count, word + " in A"),
                   (result.scan_b.count, word + " in B"),
                   (result.missing_from_b.count, "In A but not in B"),
                   (result.missing_from_a.count, "In B but not in A"))
        for column, ((number, caption), (value, text)) in enumerate(zip(self.totals, numbers)):
            number.configure(text="{:,}".format(value))
            if column >= 2:  # the two "missing" totals
                number.configure(style="Missing.TLabel" if value else "None.TLabel")
            caption.configure(text=text)
        self.sentence.configure(text="\n".join(compare.plain_sentences(result)))
        self.used.configure(text=compare.settings_line(result))

        self.missing_b.show(result.scan_a, result.missing_from_b, "A", result.word)
        self.missing_a.show(result.scan_b, result.missing_from_a, "B", result.word)
        self.duplicates.show(result)
        self.skipped.fill(((compare.display(s.path), s.reason), s) for s in result.skipped)
        if result.skipped:
            self.tabs.add(self.skipped, text="Skipped ({:,})".format(len(result.skipped)))
        else:
            self.tabs.hide(self.skipped)
        self.tabs.select(self.missing_b)
        self.message.pack_forget()
        self.results.pack(fill="both", expand=True, pady=(px(self, 12), 0))


def style_window(root):
    normal = font.nametofont("TkDefaultFont")
    family = normal.actual("family")
    for name in ("TkDefaultFont", "TkTextFont", "TkHeadingFont"):
        font.nametofont(name).configure(family=family, size=10)
    bold = (family, 10, "bold")

    root.configure(background=PAGE)
    style = ttk.Style(root)
    style.theme_use("clam")  # Windows' own theme ignores most colours
    style.configure(".", background=PAGE, foreground=INK, bordercolor=LINE,
                    lightcolor=CARD, darkcolor=CARD, troughcolor=PAGE, focuscolor=FOREST)

    style.configure("Card.TFrame", background=CARD)
    style.configure("Header.TFrame", background=FOREST)
    for name, background, colour, text_font in (
            ("Title", FOREST, "#ffffff", (family, 17, "bold")),
            ("Subtitle", FOREST, "#d3e2d8", (family, 10)),
            ("Card", CARD, INK, (family, 10)),
            ("CardBold", CARD, INK, bold),
            ("CardQuiet", CARD, QUIET, (family, 10)),
            ("Quiet", PAGE, QUIET, (family, 9)),
            ("Good", PAGE, GOOD, (family, 10)),
            ("Headline", CARD, FOREST, (family, 20, "bold")),
            ("Sentence", PAGE, INK, (family, 12)),
            ("Total", CARD, INK, (family, 18, "bold")),
            ("Missing", CARD, ATTENTION, (family, 18, "bold")),
            ("None", CARD, GOOD, (family, 18, "bold"))):
        style.configure(name + ".TLabel", background=background, foreground=colour,
                        font=text_font)

    pad = (px(root, 14), px(root, 5))
    style.configure("TButton", background=CARD, padding=pad)
    style.map("TButton",
              background=[("disabled", PAGE), ("active", FOREST_PALE)],
              foreground=[("disabled", "#9a9f9b")])
    style.configure("Main.TButton", background=FOREST, foreground="#ffffff", font=bold,
                    bordercolor=FOREST, lightcolor=FOREST, darkcolor=FOREST,
                    focuscolor="#ffffff", padding=(px(root, 26), px(root, 6)))
    style.map("Main.TButton",
              background=[("disabled", "#a9b8af"), ("active", FOREST_DARK)],
              foreground=[("disabled", "#ffffff")],
              **{colour: [("disabled", "#a9b8af")]
                 for colour in ("bordercolor", "lightcolor", "darkcolor")})
    style.configure("Choice.Toolbutton", background=CARD, foreground=INK, padding=pad,
                    relief="raised", borderwidth=1)
    style.map("Choice.Toolbutton",
              background=[("selected", "disabled", "#a9b8af"), ("selected", FOREST),
                          ("disabled", PAGE), ("active", FOREST_PALE)],
              foreground=[("selected", "#ffffff"), ("disabled", "#9a9f9b")],
              relief=[("selected", "raised")],
              **{colour: [("selected", "disabled", "#a9b8af"), ("selected", FOREST)]
                 for colour in ("bordercolor", "lightcolor", "darkcolor")})
    style.configure("TEntry", fieldbackground=CARD, padding=px(root, 5))
    style.map("TEntry", fieldbackground=[("disabled", PAGE)],
              bordercolor=[("focus", FOREST)], lightcolor=[("focus", FOREST)])
    style.configure("Horizontal.TProgressbar", background=FOREST, troughcolor=FOREST_PALE,
                    bordercolor=FOREST_PALE, lightcolor=FOREST, darkcolor=FOREST)
    for name in ("Vertical.TScrollbar", "Horizontal.TScrollbar"):
        style.configure(name, background="#cfcbbf", troughcolor=STRIPE, bordercolor=STRIPE,
                        lightcolor="#cfcbbf", darkcolor="#cfcbbf", arrowcolor=QUIET,
                        gripcount=0)

    style.configure("TNotebook", background=PAGE, tabmargins=0)
    style.configure("TNotebook.Tab", background="#e6e2d7", foreground=QUIET,
                    padding=(px(root, 16), px(root, 6)))
    style.map("TNotebook.Tab",
              background=[("selected", CARD), ("active", FOREST_PALE)],
              foreground=[("selected", FOREST)],
              lightcolor=[("selected", CARD)],
              padding=[("selected", (px(root, 16), px(root, 6)))],
              expand=[("selected", (0, 0, 0, 0))])
    style.configure("TPanedwindow", background=CARD)

    style.layout("Treeview", [("Treeview.treearea", {"sticky": "nsew"})])  # no outline
    style.configure("Treeview", background=CARD, fieldbackground=CARD, foreground=INK,
                    rowheight=int(normal.metrics("linespace") * 1.6))
    style.map("Treeview", background=[("selected", FOREST_PALE)],
              foreground=[("selected", INK)])
    style.configure("Treeview.Heading", background="#ebe8de", foreground=INK, font=bold,
                    relief="flat", padding=(px(root, 6), px(root, 4)))
    style.map("Treeview.Heading", background=[("active", "#ebe8de")])


def window_icon(root):
    """Two overlapping photos, drawn here so there is no picture file to lose."""
    icon = tk.PhotoImage(master=root, width=32, height=32)
    for colour, left, top, right, bottom in (
            ("#8fb39d", 2, 3, 22, 20), (CARD, 8, 10, 31, 30), (FOREST, 9, 11, 30, 29),
            ("#f2c14e", 23, 14, 27, 18)):
        icon.put(colour, to=(left, top, right, bottom))
    for step in range(8):  # a hill
        icon.put("#dce8df", to=(18 - step - 1, 19 + step, 18 + step + 1, 20 + step))
    return icon


def make_window():
    if os.name == "nt":
        # Without this, Windows blurs the window on high-resolution screens.
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (AttributeError, OSError):
            pass
    root = tk.Tk()
    width = min(px(root, 1080), root.winfo_screenwidth())
    height = min(px(root, 860), root.winfo_screenheight() - px(root, 80))
    root.geometry("{}x{}".format(width, height))
    if os.name == "nt" and height < px(root, 860):
        root.state("zoomed")  # a small screen, so use all of it
    root.minsize(min(px(root, 860), width), min(px(root, 640), height))
    style_window(root)
    root.icon = window_icon(root)  # kept, or Python would throw the picture away
    root.iconphoto(True, root.icon)
    return root, App(root)


if __name__ == "__main__":
    window, app = make_window()
    window.mainloop()
