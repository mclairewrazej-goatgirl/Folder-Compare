import csv
import os
import re
import shutil
import subprocess
import sys
import unittest
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import compare
import pdf_writer
import report
from test_compare import TemporaryFolders


class SavedReport(TemporaryFolders):
    def setUp(self):
        super().setUp()
        self.out = os.path.join(self.base, "Reports")
        os.mkdir(self.out)

    def save(self, **options):
        self.result = self.run_compare(**options)
        self.saved = report.save_all(self.result, self.out)
        return self.saved

    def rows(self):
        with open(os.path.join(self.saved, report.CSV_NAME), encoding="utf-8-sig",
                  newline="") as file:
            return list(csv.DictReader(file))

    def pdf_text(self):
        with open(os.path.join(self.saved, report.PDF_NAME), "rb") as file:
            data = file.read()
        pages = re.findall(rb"stream\n(.*?)\nendstream", data, re.S)
        text = b"\n".join(zlib.decompress(page) for page in pages)
        lines = re.findall(rb"Td \((.*)\) Tj", text)
        return re.sub(rb"\\(.)", rb"\1", b"\n".join(lines)).decode("cp1252")


class ReportTests(SavedReport):
    def test_csv_results(self):
        self.add(self.a, "Site 1/same.jpg", 10)
        self.add(self.b, "Site 1/SAME.JPG", 10)
        self.add(self.a, "Site 1/resized.jpg", 10)
        self.add(self.b, "Site 1/resized.jpg", 11)
        self.add(self.a, "Site 1/moved.jpg", 20)
        self.add(self.b, "Other/moved.jpg", 20)
        self.add(self.a, "2019/only, \"quoted\".jpg" if os.name != "nt" else "2019/only, a.jpg")
        self.add(self.a, "Site 1/empty.jpg", 0)
        for match_by in ("name", "path"):
            self.save(match_by=match_by)
            rows = self.rows()
            self.assertEqual(len(rows), self.result.scan_a.count + self.result.scan_b.count)
            found = {row["File"]: row for row in rows if row["Folder"] == "A"}
            self.assertEqual(found["same.jpg"]["Result"], report.SAME)
            self.assertEqual(found["resized.jpg"]["Result"], report.RESIZED)
            self.assertEqual(found["moved.jpg"]["Result"], report.MOVED)
            self.assertEqual(found["moved.jpg"]["Found_in_other_folder"],
                             os.path.join(self.b, "Other", "moved.jpg"))
            self.assertEqual(found["moved.jpg"]["Full_path"],
                             os.path.join(self.a, "Site 1", "moved.jpg"))
            self.assertIn("Empty file", found["empty.jpg"]["Notes"])
            only = [row for row in found.values() if row["File"].startswith("only")][0]
            self.assertEqual((only["Result"], only["Year"]), ("Only in A", "2019"))
            # The Missing column has to agree with what the window says.
            for letter, side in (("A", self.result.missing_from_b),
                                 ("B", self.result.missing_from_a)):
                self.assertEqual(sum(row["Missing"] == "Yes" and row["Folder"] == letter
                                     for row in rows), side.count)

    def test_csv_results_by_contents(self):
        def write(root, path, contents):
            with open(self.add(root, path), "wb") as file:
                file.write(contents)

        write(self.a, "Site 1/same.jpg", b"same")
        write(self.b, "Site 1/same.jpg", b"same")
        write(self.a, "Site 1/changed.jpg", b"old one")
        write(self.b, "Site 1/changed.jpg", b"new one")
        write(self.a, "Site 1/RCNX0001.JPG", b"a pika")
        write(self.b, "Best/pika.jpg", b"a pika")
        write(self.a, "Copy/again.jpg", b"a pika")
        self.save(match_by="contents")
        found = {row["File"]: row for row in self.rows() if row["Folder"] == "A"}
        self.assertEqual(found["same.jpg"]["Result"], report.SAME)
        self.assertEqual(found["changed.jpg"]["Result"], report.CHANGED)
        self.assertEqual(found["changed.jpg"]["Missing"], "Yes")
        self.assertEqual(found["RCNX0001.JPG"]["Result"], report.RENAMED)
        self.assertEqual(found["RCNX0001.JPG"]["Copies_in_same_folder"], "2")
        self.assertEqual(found["RCNX0001.JPG"]["Found_in_other_folder"],
                         os.path.join(self.b, "Best", "pika.jpg"))
        text = self.pdf_text()
        self.assertIn("Copy + Site 1", text)
        self.assertIn("fingerprint", text)
        self.assertNotIn("The files were not opened", text)

    def test_years(self):
        for folder, name, year in (
                ("Alpine", "20210713_050000.wav", "2021"),
                ("2015 bird recordings/T14_15June2016", "STE-007.wav", "2016"),
                ("2015/Site 2", "RCNX2019.JPG", "2019"),
                ("Site 20155", "12345678.jpg", ""),
                ("Site 1", "RCNX0001.JPG", ""),
                ("Plans 2099", "x.jpg", "")):
            self.assertEqual(report.find_year(folder.replace("/", os.sep), name, 2027), year)

    def test_pdf(self):
        self.add_many(self.a, "Birds 2021/Site (1)", 12)
        self.add_many(self.a, "Birds 2021/Copy", 12)
        self.add_many(self.b, "Birds 2021/Site (1)", 11)
        self.save()
        text = self.pdf_text()
        for expected in ("1. Result", "2 of the 24 photos in A were not found in B.",
                         "Every photo in B was also found in A.", "2021",
                         "Birds 2021 \\ Copy + Birds 2021 \\ Site (1)", "Page 1 of"):
            self.assertIn(expected, text)

    def test_pdf_wraps_long_names(self):
        lines = pdf_writer.wrap("word " + "x" * 300, 100, 9)
        self.assertEqual("".join(lines).replace("word", ""), "x" * 300)
        self.assertTrue(all(pdf_writer.text_width(line, 9) <= 100 for line in lines))

    def test_empty_folders(self):
        self.save()
        self.assertEqual(self.rows(), [])
        self.assertIn("No photos were found in A.", self.pdf_text())

    def test_never_saves_inside_a_compared_folder(self):
        self.add(self.a, "Site 1/one.jpg")
        with self.assertRaises(report.CannotSave):
            report.save_all(self.run_compare(), os.path.join(self.a, "Site 1"))
        self.assertEqual(os.listdir(os.path.join(self.a, "Site 1")), ["one.jpg"])

    def test_cancelling_leaves_nothing_behind(self):
        self.add(self.a, "Site 1/one.jpg")
        with self.assertRaises(compare.Cancelled):
            report.save_all(self.run_compare(), self.out, cancelled=lambda: True)
        self.assertEqual(os.listdir(self.out), [])

    def test_saving_twice_keeps_both(self):
        import datetime
        now = datetime.datetime(2026, 12, 22, 13, 46)
        result = self.run_compare()
        self.assertNotEqual(report.save_all(result, self.out, now=now),
                            report.save_all(result, self.out, now=now))


@unittest.skipUnless(shutil.which("Rscript"), "R is not installed")
class RScriptTests(SavedReport):
    """Runs the saved R script for real, on practice folders."""

    def files(self, root):
        return {os.path.relpath(os.path.join(path, name), root).replace(os.sep, "/")
                for path, _, names in os.walk(root) for name in names}

    def write(self, root, path, contents):
        full = self.add(root, path)
        with open(full, "wb") as file:
            file.write(contents)

    def run_r(self, answer="", **settings):
        with open(os.path.join(self.saved, report.R_NAME), encoding="utf-8") as file:
            code = file.read()
        for name, value in settings.items():
            code, count = re.subn(r"(?m)^{}( *)<- .*$".format(name),
                                  lambda match: "{} <- {}".format(name, value), code)
            self.assertEqual(count, 1, name)
        path = os.path.join(self.base, "run.R")
        with open(path, "w", encoding="utf-8") as file:
            # Stands in for someone typing at the prompt.
            file.write("readline <- function(...) '{}'\n".format(answer) + code)
        done = subprocess.run(["Rscript", "--vanilla", path], stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT)
        return done.returncode, done.stdout.decode("utf-8", "replace")

    def example(self):
        self.write(self.a, "Site 1/both.jpg", b"same contents")
        self.write(self.b, "Moved/BOTH.jpg", b"same contents")
        self.write(self.a, "Site 1/lookalike.jpg", b"contents one")
        self.write(self.b, "Site 1/lookalike.jpg", b"contents two")
        self.write(self.a, "Caf\u00e9 (2)/new.jpg", b"only in A")
        self.write(self.a, "Site 1/notes.txt", b"not a photo")
        self.save()

    def test_practice_changes_nothing(self):
        self.example()
        before = self.files(self.base)
        for action in ("copy", "move", "delete"):
            code, text = self.run_r(action='"{}"'.format(action), which_files='"matched"',
                                    to='"{}"'.format(self.out.replace("\\", "/")))
            self.assertEqual(code, 0, text)
            self.assertIn("only practice", text)
            self.assertEqual(self.files(self.base) - {"run.R"}, before)

    @unittest.skipUnless(os.name == "nt", "needs Windows")
    def test_full_network_paths(self):
        local_a, local_b = self.a, self.b
        for name in ("a", "b", "out"):
            path = getattr(self, name)
            setattr(self, name, "\\\\localhost\\{}${}".format(path[0], path[2:]))
        if not os.path.isdir(self.a):
            self.skipTest("this computer doesn't allow a practice network folder")
        self.example()
        self.assertIn(self.a, self.pdf_text().replace("\n", ""))
        code, text = self.run_r(practice="FALSE")
        self.assertEqual(code, 0, text)
        self.assertIn("Copied: 1", text)
        self.assertIn("Caf\u00e9 (2)/new.jpg", self.files(local_b))
        code, text = self.run_r("DELETE", practice="FALSE", action='"delete"',
                                which_files='"matched"', only_files='c("Site 1/both.jpg")')
        self.assertEqual(code, 0, text)
        self.assertIn("Deleted: 1", text)
        self.assertNotIn("Site 1/both.jpg", self.files(local_a))

    def test_copy_missing_files(self):
        self.example()
        code, text = self.run_r(practice="FALSE")
        self.assertEqual(code, 0, text)
        self.assertIn("Copied: 1", text)
        self.assertIn("Caf\u00e9 (2)/new.jpg", self.files(self.b))
        self.assertIn("Caf\u00e9 (2)/new.jpg", self.files(self.a))
        self.assertTrue(any(name.startswith("Record of copy") for name in os.listdir(self.saved)))
        self.assertIn("already there: 1", self.run_r(practice="FALSE")[1])

    def test_never_replaces_a_file(self):
        self.example()
        code, text = self.run_r(practice="FALSE", which_files='"matched"')
        self.assertEqual(code, 0, text)
        with open(os.path.join(self.b, "Site 1", "lookalike.jpg"), "rb") as file:
            self.assertEqual(file.read(), b"contents two")

    def test_delete_checks_contents(self):
        self.example()
        code, text = self.run_r("DELETE", practice="FALSE", action='"delete"',
                                which_files='"matched"')
        self.assertEqual(code, 0, text)
        self.assertIn("Deleted: 1", text)
        left = self.files(self.a)
        self.assertNotIn("Site 1/both.jpg", left)
        self.assertIn("Site 1/lookalike.jpg", left)
        self.assertEqual(len(self.files(self.b)), 2)

    def test_delete_finds_a_copy_with_another_name(self):
        self.write(self.a, "Site 1/RCNX0001.JPG", b"a pika")
        self.write(self.b, "Best/pika.jpg", b"a pika")
        self.save(match_by="contents")
        code, text = self.run_r("DELETE", practice="FALSE", action='"delete"',
                                which_files='"matched"')
        self.assertEqual(code, 0, text)
        self.assertIn("Deleted: 1", text)
        self.assertEqual(self.files(self.a), set())
        self.assertEqual(self.files(self.b), {"Best/pika.jpg"})

    def test_delete_keeps_the_only_copy(self):
        self.example()
        code, text = self.run_r("DELETE", practice="FALSE", action='"delete"')
        self.assertIn("Kept: no other copy was found: 1", text)
        self.assertEqual(len(self.files(self.a)), 4)

    def test_delete_needs_the_word_typed(self):
        self.example()
        code, text = self.run_r("yes", practice="FALSE", action='"delete"',
                                which_files='"matched"')
        self.assertIn("Nothing was changed", text)
        self.assertEqual(len(self.files(self.a)), 4)

    def test_deleting_every_duplicate_keeps_them_all(self):
        # Two copies in A and none in B. Each must not count as the other's backup.
        self.write(self.a, "One/x.jpg", b"xx")
        self.write(self.a, "Two/x.jpg", b"xx")
        self.save()
        self.run_r("DELETE", practice="FALSE", action='"delete"')
        self.assertEqual(len(self.files(self.a)), 2)
        code, text = self.run_r("DELETE", practice="FALSE", action='"delete"',
                                in_folders='c("Two")')
        self.assertIn("Deleted: 1", text)
        self.assertEqual(self.files(self.a), {"One/x.jpg"})

    def test_move_a_whole_folder(self):
        self.example()
        place = os.path.join(self.base, "Elsewhere")
        code, text = self.run_r("MOVE", practice="FALSE", action='"move"', which_files='"all"',
                                in_folders='c("Site 1")',
                                to='"{}"'.format(place.replace("\\", "/")))
        self.assertEqual(code, 0, text)
        self.assertEqual(self.files(place),
                         {"Site 1/both.jpg", "Site 1/lookalike.jpg", "Site 1/notes.txt"})
        self.assertFalse(os.path.exists(os.path.join(self.a, "Site 1")))
        self.assertEqual(self.files(self.a), {"Caf\u00e9 (2)/new.jpg"})

    def test_unsafe_settings_are_refused(self):
        self.example()
        before = self.files(self.base)
        for settings in ({"only_files": 'c("../B/Moved/BOTH.jpg")'}, {"in_folders": 'c(".")'},
                         {"which_files": '"all"'}, {"in_folders": 'c("Not here")'}):
            code, text = self.run_r("DELETE", practice="FALSE", action='"delete"',
                                    must_have_copy="FALSE", **settings)
            self.assertNotEqual(code, 0, text)
            self.assertEqual(self.files(self.base) - {"run.R"}, before)

    def test_overlapping_folders_cannot_be_deleted(self):
        self.write(self.a, "Site 1/x.jpg", b"xx")
        self.b = os.path.join(self.a, "Site 1")
        self.save()
        code, text = self.run_r("DELETE", practice="FALSE", action='"delete"',
                                which_files='"matched"')
        self.assertNotEqual(code, 0, text)
        self.assertEqual(self.files(self.a), {"Site 1/x.jpg"})

    def test_a_file_list_cut_short_is_refused(self):
        self.example()
        path = os.path.join(self.saved, report.CSV_NAME)
        with open(path, encoding="utf-8") as file:
            lines = file.readlines()
        with open(path, "w", encoding="utf-8") as file:
            file.writelines(lines[:-1])
        self.assertIn("cut short", self.run_r()[1])

    def test_linked_folders_are_left_alone(self):
        self.example()
        outside = os.path.join(self.base, "Outside")
        self.write(outside, "precious.jpg", b"keep me")
        link = os.path.join(self.a, "Site 1", "Link")
        if os.name == "nt":
            import _winapi
            _winapi.CreateJunction(outside, link)
        else:
            os.symlink(outside, link)
        code, text = self.run_r("DELETE", practice="FALSE", action='"delete"',
                                which_files='"all"', in_folders='c("Site 1")',
                                must_have_copy="FALSE")
        self.assertEqual(code, 0, text)
        self.assertEqual(self.files(outside), {"precious.jpg"}, text)
        self.assertFalse(os.path.exists(os.path.join(self.a, "Site 1", "both.jpg")))


if __name__ == "__main__":
    unittest.main()
