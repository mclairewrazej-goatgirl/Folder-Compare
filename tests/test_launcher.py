"""Runs Start Folder Compare.bat for real. Only works on Windows, with Git installed."""

import os
import shutil
import stat
import subprocess
import tempfile
import unittest

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LAUNCHER = "Start Folder Compare.bat"


@unittest.skipUnless(os.name == "nt" and shutil.which("git"), "needs Windows and Git")
class LauncherTests(unittest.TestCase):
    def setUp(self):
        self.base = os.path.join(tempfile.mkdtemp(), "My (test) & folder")
        self.addCleanup(self.clear, os.path.dirname(self.base))
        self.work = os.path.join(self.base, "work")
        self.online = os.path.join(self.base, "online.git")
        self.copy = os.path.join(self.base, "copy")
        os.makedirs(self.work)
        for name in os.listdir(PROJECT):
            if name.endswith((".py", ".R", ".bat")) or name == ".gitattributes":
                shutil.copy(os.path.join(PROJECT, name), self.work)
        self.write(self.work, "folder_compare.py", "print('OPENED version 1')\n")
        self.git(self.work, "init", "-q")
        self.commit("First")
        self.git(self.base, "clone", "-q", "--bare", self.work, self.online)
        self.git(self.work, "remote", "add", "origin", self.online)
        self.git(self.base, "clone", "-q", self.online, self.copy)

    @staticmethod
    def clear(folder):
        def make_writable(remove, path, _):
            os.chmod(path, stat.S_IWRITE)
            remove(path)
        shutil.rmtree(folder, onerror=make_writable)

    def write(self, folder, name, text):
        with open(os.path.join(folder, name), "w", newline="") as file:
            file.write(text)

    def read(self, folder, name):
        with open(os.path.join(folder, name), newline="") as file:
            return file.read()

    def git(self, folder, *command):
        subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.com",
                        *command], cwd=folder, check=True)

    def commit(self, message):
        self.git(self.work, "add", ".")
        self.git(self.work, "commit", "-q", "-m", message)

    def publish(self, text="print('OPENED version 2')\n"):
        self.write(self.work, "folder_compare.py", text)
        self.commit("Second")
        self.git(self.work, "push", "-q", "origin", "HEAD")

    def launch(self):
        done = subprocess.run('cmd /d /c ""{}""'.format(os.path.join(self.copy, LAUNCHER)),
                              stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, timeout=120)
        text = done.stdout.decode("utf-8", "replace")
        self.assertEqual(text.count("OPENED"), 1, text)
        self.assertEqual(done.returncode, 0, text)
        return text

    def test_gets_the_newest_version(self):
        self.publish()
        text = self.launch()
        self.assertIn("OPENED version 2", text)
        self.assertIn("You have the newest version", text)

    def test_the_launcher_itself_can_be_updated(self):
        # Windows reads a .bat file as it goes, so changing it while it runs is risky.
        old = self.read(self.work, LAUNCHER)
        self.write(self.work, LAUNCHER, old.replace(
            "setlocal\r\n", "setlocal\r\n" + "rem A longer file than before\r\n" * 60
            + "echo NEW LAUNCHER\r\n", 1))
        self.publish()
        text = self.launch()
        self.assertEqual(text.count("NEW LAUNCHER"), 1, text)
        self.assertIn("OPENED version 2", text)

    def test_opens_when_offline(self):
        os.rename(self.online, self.online + ".gone")
        text = self.launch()
        self.assertIn("OPENED version 1", text)
        self.assertIn("Could not update", text)

    def test_never_overwrites_your_own_changes(self):
        self.publish()
        self.write(self.copy, "folder_compare.py", "print('OPENED my version')\n")
        text = self.launch()
        self.assertIn("OPENED my version", text)
        self.assertIn("Could not update", text)

    def test_never_merges_your_own_commits(self):
        self.publish()
        self.write(self.copy, "mine.txt", "mine")
        self.git(self.copy, "add", ".")
        self.git(self.copy, "commit", "-q", "-m", "Mine")
        text = self.launch()
        self.assertIn("OPENED version 1", text)
        self.assertIn("Could not update", text)
        self.assertFalse(os.path.exists(os.path.join(self.copy, ".git", "MERGE_HEAD")))

    def test_zip_copy_does_not_look_for_updates(self):
        self.clear(os.path.join(self.copy, ".git"))
        text = self.launch()
        self.assertIn("OPENED version 1", text)
        self.assertNotIn("GitHub", text)


if __name__ == "__main__":
    unittest.main()
