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

APP_NAME = "Folder Compare"
ROWS_AT_A_TIME = 500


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

    def __init__(self, folder_a, folder_b, same_path, all_files):
        super().__init__(daemon=True)
        self.folder_a = folder_a
        self.folder_b = folder_b
        self.same_path = same_path
        self.all_files = all_files
        self.stop = threading.Event()
        self.stage = "Starting"
        self.count = 0
        self.result = None
        self.error = None

    def _progress(self, count):
        self.count = count

    def _scan(self, letter, folder):
        self.count = 0
        self.stage = "Scanning Folder " + letter
        extensions = None if self.all_files else compare.PHOTO_EXTENSIONS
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
            self.stage = "Comparing"
            self.result = compare.compare_scans(
                scan_a, scan_b, self.same_path, self.all_files, self.stop.is_set)
        except (compare.Cancelled, compare.FolderUnreadable):
            pass
        except MemoryError:
            self.error = "This computer ran out of memory. Try comparing smaller folders."
        except Exception as error:
            self.error = "Something went wrong, so there are no results.\n\n{}: {}".format(
                type(error).__name__, error)


# ------------------------------------------------------------------ the window

class Table(ttk.Frame):
    """A list with columns and scrollbars. Long lists are filled in a bit at a time."""

    def __init__(self, parent, columns, height=8):
        super().__init__(parent)
        names = [name for name, width, stretch in columns]
        self.tree = ttk.Treeview(self, columns=names, show="headings",
                                 height=height, selectmode="browse")
        for name, width, stretch in columns:
            self.tree.heading(name, text=name, anchor="w")
            self.tree.column(name, width=width, minwidth=60, stretch=stretch, anchor="w")
        down = ttk.Scrollbar(self, orient="vertical", command=self.tree.yview)
        across = ttk.Scrollbar(self, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=down.set, xscrollcommand=across.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        down.grid(row=0, column=1, sticky="ns")
        across.grid(row=1, column=0, sticky="ew")
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)
        self.items = {}
        self._waiting = None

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
            self.items[self.tree.insert("", "end", values=values)] = item
        self._waiting = self.after(5, self._add_some, rows)

    def item_at(self, event):
        return self.items.get(self.tree.identify_row(event.y))

    def selected(self):
        chosen = self.tree.selection()
        return self.items.get(chosen[0]) if chosen else None


class MissingTab(ttk.Frame):
    """Folders with missing photos on top, and the clicked folder's photos below."""

    def __init__(self, parent, open_folder):
        super().__init__(parent, padding=8)
        self.open_folder = open_folder
        self.scan = None
        self.heading = ttk.Label(self)
        self.heading.pack(anchor="w", pady=(0, 6))
        panes = ttk.PanedWindow(self, orient="vertical")
        panes.pack(fill="both", expand=True)

        self.folders = Table(panes, [("Folder", 620, True), ("Missing", 220, False)])
        panes.add(self.folders, weight=3)
        lower = ttk.Frame(panes)
        panes.add(lower, weight=2)
        self.photos_heading = ttk.Label(lower)
        self.photos_heading.pack(anchor="w", pady=6)
        self.photos = Table(lower, [("Missing photo", 620, True), ("Size (bytes)", 220, False)],
                            height=6)
        self.photos.pack(fill="both", expand=True)

        self.folders.tree.bind("<<TreeviewSelect>>", self._show_photos)
        self.folders.tree.bind("<Double-1>", self._open)

    def show(self, scan, side, here, there):
        self.scan = scan
        self.heading.configure(text=(
            "Folders in {} with photos that were not found in {}: {:,}.   "
            "Fully matched folders, not shown: {:,}.").format(
                here, there, len(side.folders), side.matched_folders))
        self.photos_heading.configure(
            text="Click a folder to list its missing photos. Double-click to open it."
            if side.folders else "")
        self.photos.fill(())
        self.folders.fill(
            ((compare.folder_label(f.folder), compare.missing_label(f)), f)
            for f in side.folders)

    def _show_photos(self, event):
        chosen = self.folders.selected()
        if chosen is None:
            return
        self.photos_heading.configure(
            text="Missing photos in " + compare.folder_label(chosen.folder))
        self.photos.fill(((compare.display(photo.name), "{:,}".format(photo.size)), photo)
                         for photo in chosen.missing)

    def _open(self, event):
        chosen = self.folders.item_at(event)
        if chosen is not None:
            self.open_folder(self.scan.full_path(chosen.folder))


class DuplicatesTab(ttk.Frame):
    def __init__(self, parent, open_folder):
        super().__init__(parent, padding=8)
        self.open_folder = open_folder
        self.heading = ttk.Label(self)
        self.heading.pack(anchor="w", pady=(0, 6))
        self.table = Table(self, [
            ("In", 60, False), ("First folder", 300, True), ("Second folder", 300, True),
            ("Shared", 90, False), ("In first", 90, False), ("In second", 90, False)])
        self.table.pack(fill="both", expand=True)
        self.table.tree.bind("<Double-1>", self._open)

    def show(self, result):
        count = len(result.duplicates_a) + len(result.duplicates_b)
        text = "Pairs of folders in the same place that share {} or more photos: {:,}.".format(
            compare.DUPLICATE_MINIMUM, count)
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
        super().__init__(root, padding=12)
        self.root = root
        self.job = None
        self.result = None
        root.title(APP_NAME)
        root.protocol("WM_DELETE_WINDOW", self._close)
        self.pack(fill="both", expand=True)

        folder_a, folder_b = load_settings()
        self.folder_a = tk.StringVar(value=folder_a)
        self.folder_b = tk.StringVar(value=folder_b)
        self.same_path = tk.BooleanVar(value=False)
        self.all_files = tk.BooleanVar(value=False)
        self.status = tk.StringVar(value="Choose two folders, then press Compare.")

        self._build_choices()
        # The note goes in before the results so it is never squeezed out of view.
        self.note = ttk.Label(self, text=compare.NOT_PROOF_NOTE, foreground="#555555")
        self.note.pack(side="bottom", anchor="w", pady=(8, 0))
        self._build_results()
        self.bind("<Configure>", self._rewrap)

    # ---- building the window

    def _build_choices(self):
        choices = ttk.Frame(self)
        choices.pack(fill="x")
        choices.columnconfigure(1, weight=1)
        self.controls = []
        for row, (label, variable) in enumerate(
                (("Folder A", self.folder_a), ("Folder B", self.folder_b))):
            ttk.Label(choices, text=label).grid(row=row, column=0, sticky="w", pady=3)
            entry = ttk.Entry(choices, textvariable=variable)
            entry.grid(row=row, column=1, sticky="ew", padx=8)
            button = ttk.Button(choices, text="Browse...",
                                command=lambda v=variable, n=label: self._browse(v, n))
            button.grid(row=row, column=2)
            self.controls += [entry, button]

        for row, label, variable, options in (
                (2, "Match by", self.same_path,
                 (("File name and size, ignoring folder names", False),
                  ("Same folder path, file name and size", True))),
                (3, "File types", self.all_files,
                 ((".jpg, .jpeg and .png", False), ("All files", True)))):
            ttk.Label(choices, text=label).grid(row=row, column=0, sticky="w", pady=3)
            line = ttk.Frame(choices)
            line.grid(row=row, column=1, columnspan=2, sticky="w", padx=8)
            for text, value in options:
                button = ttk.Radiobutton(line, text=text, variable=variable, value=value)
                button.pack(side="left", padx=(0, 18))
                self.controls.append(button)

        actions = ttk.Frame(self)
        actions.pack(fill="x", pady=(8, 8))
        self.compare_button = ttk.Button(actions, text="Compare", command=self.start)
        self.compare_button.pack(side="left")
        self.controls.append(self.compare_button)
        self.cancel_button = ttk.Button(actions, text="Cancel", command=self.cancel,
                                        state="disabled")
        self.cancel_button.pack(side="left", padx=8)
        self.copy_button = ttk.Button(actions, text="Copy results", command=self.copy,
                                      state="disabled")
        self.copy_button.pack(side="right")
        self.bar = ttk.Progressbar(actions, mode="indeterminate", length=120)
        ttk.Label(actions, textvariable=self.status).pack(side="left", padx=8)

    def _build_results(self):
        self.results = ttk.Frame(self)  # shown once there are results
        self.totals = []
        line = ttk.Frame(self.results)
        line.pack(fill="x")
        for column in range(4):
            box = ttk.Frame(line)
            box.grid(row=0, column=column, sticky="w")
            line.columnconfigure(column, weight=1, uniform="totals")
            number = ttk.Label(box, style="Total.TLabel")
            number.pack(anchor="w")
            caption = ttk.Label(box)
            caption.pack(anchor="w")
            self.totals.append((number, caption))
        self.sentence = ttk.Label(self.results, style="Sentence.TLabel")
        self.sentence.pack(anchor="w", pady=(8, 2))
        self.used = ttk.Label(self.results, foreground="#555555")
        self.used.pack(anchor="w", pady=(0, 8))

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

    def _rewrap(self, event):
        if event.widget is self:
            for label in (self.note, self.sentence, self.used):
                label.configure(wraplength=max(200, event.width - 30))

    # ---- buttons

    def _browse(self, variable, label):
        current = clean_path(variable.get())
        chosen = filedialog.askdirectory(
            parent=self.root, title="Choose " + label, mustexist=True,
            initialdir=current if os.path.isdir(current) else None)
        if chosen:
            variable.set(os.path.normpath(chosen))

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
        self._set_running(True)
        self.job = Job(folders[0], folders[1], self.same_path.get(), self.all_files.get())
        self.job.start()
        self._check_job(self.job)

    def cancel(self):
        if not self.job:
            return
        # Don't wait for the background work: a slow network drive could take a
        # while to answer. It stops by itself, and its results are ignored.
        self.job.stop.set()
        self.job = None
        self._set_running(False)
        self.status.set("Cancelled. There are no results because it did not finish.")

    def copy(self):
        if self.result:
            copy_text(self.root, compare.summary_text(self.result))
            self.status.set("Results copied. You can paste them into an email or document.")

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
        self.root.destroy()

    # ---- while it runs, and when it finishes

    def _set_running(self, running):
        for control in self.controls:
            control.configure(state="disabled" if running else "normal")
        self.cancel_button.configure(state="normal" if running else "disabled")
        self.copy_button.configure(state="normal" if self.result else "disabled")
        if running:
            self.bar.pack(side="left", after=self.cancel_button)
            self.bar.start(15)
        else:
            self.bar.stop()
            self.bar.pack_forget()

    def _check_job(self, job):
        if job is not self.job:
            return  # it was cancelled
        if job.is_alive():
            if job.stage == "Comparing":
                self.status.set("Comparing the two folders...")
            else:
                word = "files" if job.all_files else "photos"
                self.status.set("{}: {:,} {} so far".format(job.stage, job.count, word))
            self.after(100, self._check_job, job)
            return
        self.job = None
        self.result = job.result
        self._set_running(False)
        if job.result:
            self.status.set("Finished.")
            self._show(job.result)
        else:
            self.status.set("There are no results.")
            messagebox.showerror(APP_NAME, job.error)

    def _show(self, result):
        word = "Files" if result.all_files else "Photos"
        numbers = ((result.scan_a.count, word + " in A"),
                   (result.scan_b.count, word + " in B"),
                   (result.missing_from_b.count, "In A but not in B"),
                   (result.missing_from_a.count, "In B but not in A"))
        for (number, caption), (value, text) in zip(self.totals, numbers):
            number.configure(text="{:,}".format(value))
            caption.configure(text=text)
        self.sentence.configure(text="\n".join(compare.plain_sentences(result)))
        self.used.configure(text=compare.settings_line(result))

        self.missing_b.show(result.scan_a, result.missing_from_b, "A", "B")
        self.missing_a.show(result.scan_b, result.missing_from_a, "B", "A")
        self.duplicates.show(result)
        self.skipped.fill(((compare.display(s.path), s.reason), s) for s in result.skipped)
        if result.skipped:
            self.tabs.add(self.skipped, text="Skipped ({:,})".format(len(result.skipped)))
        else:
            self.tabs.hide(self.skipped)
        self.tabs.select(self.missing_b)
        self.results.pack(fill="both", expand=True)


def make_window():
    if os.name == "nt":
        # Without this, Windows blurs the window on high-resolution screens.
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (AttributeError, OSError):
            pass
    root = tk.Tk()
    scale = max(1.0, root.winfo_fpixels("1i") / 96)
    width = min(int(1000 * scale), root.winfo_screenwidth())
    height = min(int(760 * scale), root.winfo_screenheight() - 80)
    root.geometry("{}x{}".format(width, height))
    root.minsize(min(int(720 * scale), width), min(int(560 * scale), height))
    style = ttk.Style(root)
    normal = font.nametofont("TkDefaultFont")
    style.configure("Treeview", rowheight=int(normal.metrics("linespace") * 1.4))
    style.configure("Total.TLabel", font=(normal.actual("family"), 18, "bold"))
    style.configure("Sentence.TLabel", font=(normal.actual("family"), 11))
    return root, App(root)


if __name__ == "__main__":
    window, app = make_window()
    window.mainloop()
