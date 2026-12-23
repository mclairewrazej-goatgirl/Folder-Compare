"""Presses the real window's buttons. Skipped if there is no screen to show it on."""

import gc
import os
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

try:
    import tkinter
    import folder_compare
except ImportError:
    raise unittest.SkipTest("tkinter is not installed")


class WindowTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = os.path.realpath(temporary.name)
        self.a = os.path.join(self.base, "A")
        self.b = os.path.join(self.base, "B")
        for root, count in ((self.a, 12), (self.b, 11)):
            for folder in ("Site 1", "Site 2"):
                os.makedirs(os.path.join(root, folder))
                for number in range(count if folder == "Site 1" else 3):
                    name = "RCNX{:04}.JPG".format(number)
                    with open(os.path.join(root, folder, name), "wb") as file:
                        file.write(b"x" * (number + (1 if folder == "Site 1" else 50)))
        self.settings = os.path.join(self.base, "profile", "settings.json")
        patch = mock.patch("folder_compare.settings_file", lambda: self.settings)
        patch.start()
        self.addCleanup(patch.stop)
        # A real message box would wait forever for someone to press OK.
        patch = mock.patch("folder_compare.messagebox")
        self.messagebox = patch.start()
        self.addCleanup(patch.stop)
        self.open_window()

    def open_window(self):
        try:
            self.root, self.app = folder_compare.make_window()
        except tkinter.TclError as error:
            self.skipTest(str(error))
        self.addCleanup(self.close_window, self.root)
        self.root.update()

    @staticmethod
    def close_window(root):
        try:
            root.destroy()
        except tkinter.TclError:
            pass  # already closed
        gc.collect()  # tkinter complains if a background thread tidies up old windows

    def compare(self, a, b):
        self.app.folder_a.set(a)
        self.app.folder_b.set(b)
        self.app.compare_button.invoke()
        deadline = time.time() + 20
        while self.app.job and time.time() < deadline:
            self.root.update()
            time.sleep(0.01)
        self.assertIsNone(self.app.job)
        self.root.update()

    def rows(self, table):
        return [table.tree.item(row, "values") for row in table.tree.get_children()]

    def test_results(self):
        self.compare(self.a, self.b)
        self.assertEqual([number.cget("text") for number, _ in self.app.totals],
                         ["15", "14", "1", "0"])
        self.assertIn("Every photo in B was also found in A.", self.app.sentence.cget("text"))
        folders = self.app.missing_b.folders
        self.assertEqual(self.rows(folders), [("Site 1", "1 of 12 missing")])

        folders.tree.selection_set(folders.tree.get_children()[0])
        self.root.update()
        self.assertEqual(self.rows(self.app.missing_b.photos), [("RCNX0011.JPG", "12")])

        with mock.patch("folder_compare.os.startfile", create=True) as startfile:
            x, y, width, height = folders.tree.bbox(folders.tree.get_children()[0])
            for _ in range(2):
                folders.tree.event_generate("<Button-1>", x=x + 5, y=y + 5)
                folders.tree.event_generate("<ButtonRelease-1>", x=x + 5, y=y + 5)
            self.root.update()
        startfile.assert_called_once_with(os.path.join(self.a, "Site 1", ""))

        self.app.copy_button.invoke()
        self.assertIn("In A but not in B: 1", self.root.clipboard_get())

    @unittest.skipUnless(os.name == "nt", "checks the Windows clipboard")
    def test_copied_results_survive_closing_the_window(self):
        site = os.path.join(self.a, "Caf\u00e9 \u6797")
        os.mkdir(site)
        with open(os.path.join(site, "NEW.JPG"), "wb"):
            pass
        self.compare(self.a, self.b)
        self.app.copy_button.invoke()
        self.root.destroy()
        copied = subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             "[Console]::OutputEncoding = [Text.Encoding]::UTF8; Get-Clipboard -Raw"],
            stdout=subprocess.PIPE, check=True).stdout.decode("utf-8")
        self.assertTrue(copied.startswith("Folder Compare results"), ascii(copied[:40]))
        self.assertIn("Caf\u00e9 \u6797: 1 of 1 missing", copied)

    def test_exact_contents(self):
        with open(os.path.join(self.b, "Site 1", "RCNX0005.JPG"), "wb") as file:
            file.write(b"y" * 6)  # the same size as the one in A, but different
        self.app.match_by.set("contents")
        self.compare(self.a, self.b)
        self.assertEqual([number.cget("text") for number, _ in self.app.totals],
                         ["15", "14", "2", "1"])
        self.assertIn("exact contents", self.app.used.cget("text"))

    def test_save_report(self):
        self.compare(self.a, self.b)
        place = os.path.join(self.base, "Reports")
        os.mkdir(place)
        with mock.patch("folder_compare.filedialog.askdirectory", return_value=place), \
                mock.patch.object(self.app, "open_folder") as open_folder:
            self.app.save_button.invoke()
            deadline = time.time() + 20
            while self.app.job and time.time() < deadline:
                self.root.update()
                time.sleep(0.01)
        self.messagebox.showwarning.assert_not_called()
        saved = open_folder.call_args[0][0]
        self.assertEqual(sorted(os.listdir(saved)),
                         ["Copy move or delete files.R", "File list.csv", "Report.pdf"])

    def test_report_is_never_saved_inside_a_compared_folder(self):
        self.compare(self.a, self.b)
        before = sorted(os.listdir(self.a))
        with mock.patch("folder_compare.filedialog.askdirectory", return_value=self.a):
            self.app.save_button.invoke()
            deadline = time.time() + 20
            while self.app.job and time.time() < deadline:
                self.root.update()
                time.sleep(0.01)
        self.messagebox.showwarning.assert_called_once()
        self.assertEqual(sorted(os.listdir(self.a)), before)

    def test_folders_are_remembered(self):
        self.compare(self.a, self.b)
        self.root.destroy()
        self.open_window()
        self.assertEqual(self.app.folder_a.get(), self.a)
        self.assertEqual(self.app.folder_b.get(), self.b)

    def test_settings_are_never_saved_inside_a_compared_folder(self):
        self.settings = os.path.join(self.a, "profile", "settings.json")
        self.compare(self.a, self.b)
        self.assertFalse(os.path.exists(os.path.dirname(self.settings)))

    def test_same_folder_warning_can_stop_the_comparison(self):
        self.messagebox.askokcancel.return_value = False
        self.compare(self.a, self.a)
        self.messagebox.askokcancel.assert_called_once()
        self.assertIsNone(self.app.result)

    def test_missing_folder_gives_a_message(self):
        self.compare(self.a, os.path.join(self.base, "not here"))
        self.messagebox.showwarning.assert_called_once()

    def test_cancel(self):
        def slow_scan(folder, extensions, progress, cancelled):
            while not cancelled():
                time.sleep(0.01)
            raise folder_compare.compare.Cancelled()

        with mock.patch("folder_compare.compare.scan_folder", slow_scan):
            self.app.folder_a.set(self.a)
            self.app.folder_b.set(self.b)
            self.app.compare_button.invoke()
            self.root.update()
            job = self.app.job
            self.app.cancel_button.invoke()
            job.join(5)
        self.assertFalse(job.is_alive())
        self.assertIsNone(self.app.result)
        self.assertEqual(self.app.headline.get(), "Cancelled")
        self.compare(self.a, self.b)  # and it can be used again afterwards
        self.assertIsNotNone(self.app.result)


if __name__ == "__main__":
    unittest.main()
