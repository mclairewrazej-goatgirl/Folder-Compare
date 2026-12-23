import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import compare


class TemporaryFolders(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = os.path.realpath(temporary.name)
        self.a = os.path.join(self.base, "A")
        self.b = os.path.join(self.base, "B")
        os.mkdir(self.a)
        os.mkdir(self.b)

    def add(self, root, path, size=100):
        full = os.path.join(root, *path.split("/"))
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "wb") as file:
            file.write(b"x" * size)
        return full

    def add_many(self, root, folder, count, size=100):
        for number in range(count):
            self.add(root, "{}/RCNX{:04}.JPG".format(folder, number), size + number)

    def run_compare(self, match_by="name", file_type="photos"):
        extensions = compare.FILE_TYPES[file_type].extensions
        scan_a = compare.scan_folder(self.a, extensions)
        scan_b = compare.scan_folder(self.b, extensions)
        if match_by == "contents":
            compare.read_contents(scan_a, scan_b)
        return compare.compare_scans(scan_a, scan_b, match_by, file_type)

    def missing(self, side):
        return {f.folder.replace(os.sep, "/"): [p.name for p in f.missing] for f in side.folders}


class MatchingTests(TemporaryFolders):
    def test_identical_folders(self):
        for root in (self.a, self.b):
            self.add_many(root, "Site 1", 3)
            self.add_many(root, "Site 2/Card 1", 2, size=500)
        for match_by in ("name", "path"):
            result = self.run_compare(match_by)
            self.assertEqual((result.scan_a.count, result.scan_b.count), (5, 5))
            self.assertEqual(result.missing_from_a.count, 0)
            self.assertEqual(result.missing_from_b.count, 0)
            self.assertEqual(result.missing_from_b.matched_folders, 2)
            self.assertEqual(compare.plain_sentences(result), [
                "Every photo in A was also found in B.",
                "Every photo in B was also found in A."])

    def test_missing_photo(self):
        self.add_many(self.a, "Site 1", 3)
        self.add_many(self.b, "Site 1", 2)
        self.add_many(self.a, "Site 2", 2, size=900)
        self.add_many(self.b, "Site 2", 2, size=900)
        result = self.run_compare()
        self.assertEqual(self.missing(result.missing_from_b), {"Site 1": ["RCNX0002.JPG"]})
        self.assertEqual(compare.missing_label(result.missing_from_b.folders[0]),
                         "1 of 3 missing")
        self.assertEqual(result.missing_from_b.matched_folders, 1)
        self.assertEqual(result.missing_from_a.count, 0)
        self.assertEqual(compare.plain_sentences(result)[0],
                         "1 of the 5 photos in A was not found in B.")

    def test_same_name_different_size(self):
        self.add(self.a, "Site 1/RCNX0001.JPG", 100)
        self.add(self.b, "Site 1/RCNX0001.JPG", 101)
        for match_by in ("name", "path"):
            result = self.run_compare(match_by)
            self.assertEqual(result.missing_from_b.count, 1)
            self.assertEqual(result.missing_from_a.count, 1)

    def test_renamed_folder(self):
        self.add_many(self.a, "Site 1", 3)
        self.add_many(self.b, "Site 1 (checked)", 3)
        self.assertEqual(self.run_compare().missing_from_b.count, 0)
        by_path = self.run_compare(match_by="path")
        self.assertEqual(by_path.missing_from_b.count, 3)
        self.assertEqual(by_path.missing_from_a.count, 3)

    def test_upper_and_lower_case(self):
        self.add(self.a, "Site 1/RCNX0001.JPG")
        self.add(self.b, "SITE 1/rcnx0001.jpg")
        for match_by in ("name", "path"):
            result = self.run_compare(match_by)
            self.assertEqual(result.scan_a.count, 1)
            self.assertEqual(result.missing_from_a.count, 0)
            self.assertEqual(result.missing_from_b.count, 0)

    def test_empty_folder(self):
        self.add_many(self.a, "Site 1", 2)
        result = self.run_compare()
        self.assertEqual(result.scan_b.count, 0)
        self.assertEqual(compare.plain_sentences(result), [
            "None of the photos in A were found in B.",
            "No photos were found in B."])

    def test_photos_directly_in_the_chosen_folder(self):
        self.add(self.a, "RCNX0001.JPG")
        result = self.run_compare()
        self.assertEqual(self.missing(result.missing_from_b), {"": ["RCNX0001.JPG"]})
        self.assertEqual(result.scan_a.full_path(""), self.a)

    def test_file_types(self):
        for name in ("one.jpg", "two.JPEG", "three.Png", "notes.txt", "clip.mp4"):
            self.add(self.a, name)
        self.assertEqual(self.run_compare().scan_a.count, 3)
        result = self.run_compare(file_type="all")
        self.assertEqual(result.scan_a.count, 5)
        self.assertIn("Files in A: 5", compare.summary_text(result))

    def test_sound_files(self):
        for name in ("20260601_050000.WAV", "20260601_060000.wav", "RCNX0001.JPG", "notes.txt"):
            self.add(self.a, "Site 1/" + name)
        self.add(self.b, "Site 1/20260601_050000.wav")
        result = self.run_compare(file_type="sound")
        self.assertEqual(self.missing(result.missing_from_b), {"Site 1": ["20260601_060000.wav"]})
        self.assertEqual(compare.plain_sentences(result)[0],
                         "1 of the 2 recordings in A was not found in B.")
        self.assertIn(compare.SOUND_NOTE, compare.summary_text(result))
        both = self.run_compare(file_type="both")
        self.assertEqual((both.scan_a.count, both.missing_from_b.count), (3, 2))
        photos = self.run_compare()
        self.assertEqual(photos.scan_a.count, 1)
        self.assertNotIn(compare.SOUND_NOTE, compare.summary_text(photos))

    def test_recorders_on_the_same_schedule(self):
        # Two sites can have different recordings with the same name and size.
        # Only "same folder path" notices that Site 2 was never copied.
        self.add(self.a, "Site 1/20260601_050000.WAV")
        self.add(self.a, "Site 2/20260601_050000.WAV")
        self.add(self.b, "Site 1/20260601_050000.WAV")
        self.assertEqual(self.run_compare(file_type="sound").missing_from_b.count, 0)
        by_path = self.run_compare(match_by="path", file_type="sound")
        self.assertEqual(self.missing(by_path.missing_from_b), {"Site 2": ["20260601_050000.WAV"]})


class ContentsTests(TemporaryFolders):
    BIG = compare.QUICK_BYTES + 5000

    def write(self, root, path, contents):
        with open(self.add(root, path), "wb") as file:
            file.write(contents)

    def test_same_name_and_size_but_different_contents(self):
        self.write(self.a, "Site 1/20260601_050000.WAV", b"wren" * 50)
        self.write(self.b, "Site 1/20260601_050000.WAV", b"loon" * 50)
        self.assertEqual(self.run_compare("name", "sound").missing_from_b.count, 0)
        result = self.run_compare("contents", "sound")
        self.assertEqual((result.missing_from_b.count, result.missing_from_a.count), (1, 1))

    def test_renamed_copy_is_found(self):
        self.write(self.a, "Site 1/RCNX0001.JPG", b"a pika")
        self.write(self.b, "Best photos/pika.jpg", b"a pika")
        self.assertEqual(self.run_compare().missing_from_b.count, 1)
        self.assertEqual(self.run_compare("contents").missing_from_b.count, 0)

    def test_big_files_that_differ_only_at_the_end(self):
        start = b"x" * self.BIG
        self.write(self.a, "one.jpg", start + b"1")
        self.write(self.b, "one.jpg", start + b"2")
        self.write(self.a, "two.jpg", b"y" + start)
        self.write(self.b, "two.jpg", b"y" + start)
        result = self.run_compare("contents")
        self.assertEqual(self.missing(result.missing_from_b), {"": ["one.jpg"]})

    def test_only_reads_what_it_needs_to(self):
        self.write(self.a, "unique size.jpg", b"z" * (self.BIG + 7))
        self.write(self.a, "early difference.jpg", b"1" + b"x" * self.BIG)
        self.write(self.b, "early difference.jpg", b"2" + b"x" * self.BIG)
        opened = []
        real_open = open

        def spy(path, *options, **more):
            opened.append(os.path.basename(path))
            return real_open(path, *options, **more)

        with mock.patch("builtins.open", spy):
            self.run_compare("contents")
        self.assertEqual(opened, ["early difference.jpg"] * 2)  # step 1 only

    def test_empty_files_match_by_name(self):
        for root, name in ((self.a, "one.jpg"), (self.a, "two.jpg"), (self.b, "one.jpg")):
            self.write(root, name, b"")
        self.assertEqual(self.missing(self.run_compare("contents").missing_from_b),
                         {"": ["two.jpg"]})

    def test_file_that_cannot_be_read_is_listed_and_never_matched(self):
        for root in (self.a, self.b):
            self.write(root, "locked.jpg", b"same")
            self.write(root, "fine.jpg", b"okay")
        real_open = open

        def refuse(path, *options, **more):
            if path == os.path.join(self.a, "locked.jpg"):
                raise PermissionError(13, "Permission denied")
            return real_open(path, *options, **more)

        with mock.patch("builtins.open", refuse):
            result = self.run_compare("contents")
        self.assertEqual(self.missing(result.missing_from_b), {"": ["locked.jpg"]})
        self.assertEqual([s.path for s in result.skipped], [os.path.join(self.a, "locked.jpg")])
        self.assertIn("incomplete", compare.plain_sentences(result)[-1])

    def test_online_only_files_are_not_downloaded(self):
        for root in (self.a, self.b):
            self.write(root, "cloud.jpg", b"same")
        with mock.patch("compare.os.stat", return_value=mock.Mock(st_file_attributes=0x400000)):
            with mock.patch("builtins.open", side_effect=AssertionError("opened a file")):
                scans = [compare.Scan(root) for root in (self.a, self.b)]
                for scan in scans:
                    scan.folders = {"": [compare.Photo("cloud.jpg", 4)]}
                compare.read_contents(*scans)
        self.assertIn("Online only", scans[0].skipped[0].reason)

    def test_duplicates_with_different_names(self):
        for number in range(12):
            self.write(self.a, "Site 1/RCNX{:04}.JPG".format(number), b"photo %02d" % number)
            self.write(self.a, "Sorted/animal {}.jpg".format(number), b"photo %02d" % number)
        self.assertEqual(self.run_compare().duplicates_a, [])
        self.assertEqual(self.run_compare("contents").duplicates_a, [
            compare.DuplicatePair("Site 1", "Sorted", 12, 12, 12)])

    def test_cancel_while_reading(self):
        self.write(self.a, "one.jpg", b"x" * 100)
        self.write(self.b, "one.jpg", b"x" * 100)
        scans = [compare.scan_folder(root) for root in (self.a, self.b)]
        stop = []
        with self.assertRaises(compare.Cancelled):
            compare.read_contents(*scans, progress=lambda *numbers: stop.append(1),
                                  cancelled=lambda: bool(stop))

    def test_progress_reaches_the_total(self):
        for root in (self.a, self.b):
            self.write(root, "one.jpg", b"x" * self.BIG)
        seen = []
        scans = [compare.scan_folder(root) for root in (self.a, self.b)]
        compare.read_contents(*scans, progress=lambda *numbers: seen.append(numbers))
        self.assertEqual(seen[-1][0], 2)
        self.assertEqual(seen[-1][3:], (2 * self.BIG, 2 * self.BIG))


class DuplicateTests(TemporaryFolders):
    def test_duplicate_folders(self):
        self.add_many(self.a, "Site 1", 12)
        self.add_many(self.a, "Copy of Site 1", 10)
        self.add_many(self.b, "Site 1", 12)
        result = self.run_compare()
        self.assertEqual(result.duplicates_a, [
            compare.DuplicatePair("Copy of Site 1", "Site 1", 10, 10, 12)])
        self.assertEqual(result.duplicates_b, [])

    def test_nine_shared_photos_is_not_enough(self):
        self.add_many(self.a, "Site 1", 9)
        self.add_many(self.a, "Site 2", 9)
        self.assertEqual(self.run_compare().duplicates_a, [])

    def test_same_names_with_different_sizes_are_not_duplicates(self):
        self.add_many(self.a, "Site 1", 12, size=100)
        self.add_many(self.a, "Site 2", 12, size=1000)
        self.assertEqual(self.run_compare().duplicates_a, [])

    def test_shared_photos_spread_over_several_folders(self):
        # Site 1 shares 12 photos in total, but only 6 with each other folder.
        self.add_many(self.a, "Site 1", 6, size=100)
        self.add_many(self.a, "Site 2", 6, size=100)
        for number in range(6):
            for folder in ("Site 1", "Site 3"):
                self.add(self.a, "{}/OTHER{}.JPG".format(folder, number))
        self.assertEqual(self.run_compare().duplicates_a, [])

    def test_three_copies_make_three_pairs(self):
        for folder in ("One", "Two", "Three"):
            self.add_many(self.a, folder, 10)
        self.assertEqual(len(self.run_compare().duplicates_a), 3)


class ReadingTests(TemporaryFolders):
    def test_nothing_is_changed_or_opened(self):
        self.add_many(self.a, "Site 1", 12)
        self.add_many(self.b, "Site 2", 5)

        def snapshot():
            return sorted((path, tuple(names), tuple(files),
                           [os.stat(os.path.join(path, f)).st_mtime_ns for f in files])
                          for path, names, files in os.walk(self.base))

        before = snapshot()
        with mock.patch("builtins.open", side_effect=AssertionError("opened a file")):
            compare.summary_text(self.run_compare())
        self.assertEqual(snapshot(), before)

    def test_unreadable_folder_is_listed_and_the_rest_carries_on(self):
        self.add(self.a, "Good/RCNX0001.JPG")
        self.add(self.b, "Good/RCNX0001.JPG")
        self.add(self.a, "Locked/RCNX0002.JPG")
        real_scandir = os.scandir

        def scandir(path):
            if os.path.basename(path) == "Locked":
                raise PermissionError(13, "Permission denied")
            return real_scandir(path)

        with mock.patch("compare.os.scandir", scandir):
            result = self.run_compare()
        self.assertEqual(result.skipped, [
            compare.Skipped(os.path.join(self.a, "Locked"), "Permission denied")])
        self.assertEqual(compare.plain_sentences(result), [
            "Every photo that could be read in A was also found in B.",
            "Every photo in B was also found in A.",
            "1 item was skipped, so these results may be incomplete."])
        self.assertIn("Locked: Permission denied", compare.summary_text(result))

    def test_unreadable_file_is_listed(self):
        class BadEntry:
            name = "BAD.JPG"

            def is_symlink(self):
                return False

            def is_dir(self, follow_symlinks=True):
                return False

            def stat(self, follow_symlinks=True):
                raise OSError(5, "Input/output error")

        class Entries:
            def __init__(self):
                self.entries = iter([BadEntry()])

            def __next__(self):
                return next(self.entries)

            def __enter__(self):
                return self

            def __exit__(self, *details):
                pass

        with mock.patch("compare.os.scandir", lambda path: Entries()):
            scan = compare.scan_folder(self.a)
        self.assertEqual(scan.count, 0)
        self.assertEqual(scan.skipped, [
            compare.Skipped(os.path.join(self.a, "BAD.JPG"), "Input/output error")])

    def test_chosen_folder_that_cannot_be_opened(self):
        with self.assertRaises(compare.FolderUnreadable):
            compare.scan_folder(os.path.join(self.base, "not here"))

    def test_recycle_bin_is_not_compared_but_is_listed(self):
        self.add(self.a, "$RECYCLE.BIN/Site 1/RCNX0001.JPG")
        scan = compare.scan_folder(self.a)
        self.assertEqual(scan.count, 0)
        self.assertEqual(len(scan.skipped), 1)

    def test_links_are_listed_and_not_followed(self):
        self.add(self.a, "Site 1/RCNX0001.JPG")
        link = os.path.join(self.a, "Loop")
        if os.name == "nt":
            import _winapi
            _winapi.CreateJunction(self.a, link)
            self.addCleanup(os.rmdir, link)
        else:
            os.symlink(self.a, link)
        scan = compare.scan_folder(self.a)
        self.assertEqual(scan.count, 1)
        self.assertEqual([s.path for s in scan.skipped], [link])

    def test_very_long_path(self):
        folder = self.a
        for _ in range(8):
            folder = os.path.join(folder, "a long folder name " * 2 + "end")
        make = compare.windows_long_path(folder) if os.name == "nt" else folder
        os.makedirs(make)
        with open(os.path.join(make, "RCNX0001.JPG"), "wb"):
            pass
        scan = compare.scan_folder(self.a)
        self.assertEqual((scan.count, scan.skipped), (1, []))
        if os.name == "nt":  # so that the temporary folder can be cleaned up
            os.remove(os.path.join(make, "RCNX0001.JPG"))
            while folder != self.a:
                os.rmdir(compare.windows_long_path(folder))
                folder = os.path.dirname(folder)

    def test_long_path_prefix(self):
        tail = "x" * 250
        self.assertEqual(compare.windows_long_path("C:\\short"), "C:\\short")
        self.assertEqual(compare.windows_long_path("C:\\" + tail), "\\\\?\\C:\\" + tail)
        self.assertEqual(compare.windows_long_path("\\\\server\\share\\" + tail),
                         "\\\\?\\UNC\\server\\share\\" + tail)

    def test_cancel(self):
        self.add_many(self.a, "Site 1", 3)
        with self.assertRaises(compare.Cancelled):
            compare.scan_folder(self.a, cancelled=lambda: True)

    def test_progress_reaches_the_total(self):
        self.add_many(self.a, "Site 1", 3)
        counts = []
        compare.scan_folder(self.a, progress=counts.append)
        self.assertEqual(counts[-1], 3)


class NetworkPathTests(TemporaryFolders):
    def test_drive_letters_that_are_not_on_a_network_stay_the_same(self):
        self.assertEqual(compare.full_network_path(self.a), self.a)
        self.assertEqual(compare.full_network_path("\\\\server\\share\\x"),
                         "\\\\server\\share\\x")

    @unittest.skipUnless(os.name == "nt", "needs Windows")
    def test_mapped_drive_gives_the_full_address(self):
        share = "\\\\localhost\\{}$".format(self.a[0])
        letter = "Q:"
        if subprocess.run(["net", "use", letter, share, "/persistent:no"],
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT).returncode:
            self.skipTest("this computer doesn't allow a practice network drive")
        self.addCleanup(subprocess.run, ["net", "use", letter, "/delete", "/y"],
                        stdout=subprocess.PIPE)
        self.add(self.a, "Site 1/RCNX0001.JPG")
        mapped = letter + self.a[2:]
        self.assertTrue(os.path.isdir(mapped))
        full = compare.full_network_path(mapped)
        self.assertEqual(full.lower(), (share + self.a[2:]).lower())
        self.assertEqual(compare.scan_folder(full).count, 1)
        self.assertIn("same folder", compare.overlap_warning(mapped, full))
        with mock.patch("compare.os.path.isdir", return_value=False):
            self.assertEqual(compare.full_network_path(mapped), mapped)


class OverlapTests(TemporaryFolders):
    def test_warnings(self):
        inner = os.path.join(self.a, "Site 1")
        os.mkdir(inner)
        self.assertIsNone(compare.overlap_warning(self.a, self.b))
        self.assertIn("same folder", compare.overlap_warning(self.a, self.a + os.sep))
        self.assertIn("A is inside", compare.overlap_warning(inner, self.a))
        self.assertIn("B is inside", compare.overlap_warning(self.a, inner))

    def test_similar_names_are_not_inside_each_other(self):
        longer = self.a + "2"
        os.mkdir(longer)
        self.assertIsNone(compare.overlap_warning(self.a, longer))


if __name__ == "__main__":
    unittest.main()
