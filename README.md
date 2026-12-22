# Folder Compare

Folder Compare looks at the photos or .wav sound recordings in two folders and shows you which ones are missing from each. For example, you can check that everything on a memory card or an old drive was copied to its new home.

**It never changes your files.** It only reads the lists of file names and sizes. It does not open, move, rename, delete or save anything in the folders you compare.

## What you need

- A Windows computer with Anaconda (or Miniconda) installed.
- [Git for Windows](https://git-scm.com/download/win), if you want to get updates or send changes. The standard choices in the installer are fine.

## Set it up

There are two ways to get Folder Compare. Use Git if you can: it stays connected to GitHub, so updating takes one command.

### With Git (recommended)

You only do this once. Open **Command Prompt** from the Start menu and run these lines one at a time:

```
mkdir "%USERPROFILE%\NotSynced\GitHub"
cd /d "%USERPROFILE%\NotSynced\GitHub"
git clone https://github.com/mclairewrazej-goatgirl/Folder-Compare.git
```

If the first line says the folder already exists, that's fine. Carry on. If you keep your projects somewhere else, use that folder instead, but keep it out of OneDrive, because OneDrive and Git don't get along.

Then open the new `Folder-Compare` folder and double-click **Start Folder Compare**. To make it easy to find, right-click that file and choose **Send to > Desktop (create shortcut)**. On Windows 11, click **Show more options** first.

### Without Git

This gives you a plain copy that can't pull or push. To update it, you download it again.

1. On this page, click the green **Code** button, then **Download ZIP**.
2. Find the ZIP file in your Downloads folder. Right-click it and choose **Extract All**. This step matters: it won't run from inside the ZIP.
3. Open the new folder and double-click **Start Folder Compare**.
4. Windows may warn you about a file from the internet. If you're happy to go ahead, click **More info**, then **Run anyway**.

### When it opens

A black window opens first, then Folder Compare. Leave the black window open while you work. It closes by itself.

## Get updates and send changes

This needs the Git setup above. Close Folder Compare first, then open Command Prompt and go to the project folder:

```
cd /d "%USERPROFILE%\NotSynced\GitHub\Folder-Compare"
```

**To get the newest version (pull):**

```
git pull
```

"Already up to date" means you have the newest version.

**To send your changes to GitHub (push):** pull first, make your changes, and open Folder Compare to check that it still works. Then run:

```
git status
git add .
git commit -m "Describe what you changed"
git push
```

`git status` lists the files you changed. Check that list before you go on, because this repo is public. Don't put photos, recordings or copied results in this folder.

The first time you push, a window may ask you to sign in to GitHub. Choose **Sign in with your browser**. Pushing only works if you own this repo or have been given access to it. Anyone can pull.

**If Git asks who you are** when you commit, run these two lines with your own details, then commit again:

```
git config --global user.name "Your Name"
git config --global user.email "you@example.com"
```

The email is saved with your changes, where anyone can see it. To keep yours private, use the "noreply" address shown in your [GitHub email settings](https://github.com/settings/emails).

**If a pull or push is refused,** nothing is lost:

- "Your local changes would be overwritten": you changed a file that also changed on GitHub. Run the `git add .` and `git commit` lines above, then `git pull --no-rebase --no-edit`, which combines the two versions.
- "Updates were rejected": GitHub has something newer. Run `git pull --no-rebase --no-edit`, then `git push` again.
- "CONFLICT": the same lines were changed in both places. Run `git merge --abort` to go back to how things were before the pull, then ask for help.

## Compare two folders

1. Use **Browse** to choose Folder A and Folder B. Subfolders are included. Your choices are remembered for next time.
2. Choose how to match photos:
   - **File name and size, ignoring folder names.** The usual choice. It still finds photos that were moved to a different folder or whose folder was renamed.
   - **Same folder path, file name and size.** Stricter. The photo must also be in the same subfolder in both places.
3. Choose the file types: photos (.jpg, .jpeg and .png), sound (.wav), photos and sound, or all files.
4. Press **Compare**. You can press **Cancel** at any time.

Very large folders can take several minutes, especially on a network or external drive.

## What the results mean

The wording changes to match the file types you chose. This table uses photos as the example.

| Result | Meaning |
| --- | --- |
| **Photos in A**, **Photos in B** | How many photos were found in each folder, including subfolders. |
| **In A but not in B** | Photos in A that have no match anywhere in B. |
| **In B but not in A** | The same, the other way round. |
| **Missing from B** tab | The folders in A that have photos B doesn't. "12 of 1,200 missing" means 12 of the 1,200 photos directly in that folder were not found. Click a folder to list them. Double-click to open it in File Explorer. |
| **Missing from A** tab | The folders in B that have photos A doesn't. |
| **Possible duplicates** tab | Pairs of folders within A, or within B, that share 10 or more photos. One may be a copy of the other. |
| **Skipped** tab | Files or folders that couldn't be read or weren't compared, and why. It only appears if there are any. When it does, the results may be incomplete. |

**Copy results** copies a text summary that you can paste into an email or document.

### Things to keep in mind

- A match means the file name and size are the same. That is strong evidence, but not proof, that two photos are identical. Cameras reuse names like RCNX0001.JPG. Don't delete photos based on this tool alone.
- **Take care with .wav files.** Recorders often name files by date and time, and recordings of the same length are usually the same size. Two recorders on the same schedule can make different recordings that look like a match. For sound, **Same folder path, file name and size** is the safer choice, and folders listed as possible duplicates may just be two recorders on the same schedule.
- If a photo is in A twice and in B once, it counts as found, not missing.
- A photo that was renamed or edited will show as missing.
- Shortcut links to other folders and the Recycle Bin are not compared. They are listed in the Skipped tab.

## If it doesn't open

The black window stays open and says what went wrong. The most common causes are running it from inside the ZIP file (use **Extract All** first) and Anaconda being installed in an unusual place.

## For anyone changing the code

`compare.py` does the comparing, `folder_compare.py` is the window, and the tests are in `tests`. It uses only Python's standard library. To run the tests:

```
python -m unittest discover -s tests
```

GitHub also runs them on Windows each time the code changes.
