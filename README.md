# Folder Compare

Folder Compare looks at the photos or .wav sound recordings in two folders and shows you which ones are missing from each. For example, you can check that everything on a memory card or an old drive was copied to its new home.

**It never changes the files you compare.** It only reads the lists of file names and sizes. It does not open, move, rename, delete or save anything in those folders. If you save a report, it comes with an optional R script that *can* copy, move or delete files, but only if you choose to run it.

## On this page

- [What you need](#what-you-need)
- [Set it up](#set-it-up)
  - [With Git (recommended)](#with-git-recommended)
  - [Without Git](#without-git)
  - [When it opens](#when-it-opens)
- [Get updates and send changes](#get-updates-and-send-changes)
- [Compare two folders](#compare-two-folders)
- [What the results mean](#what-the-results-mean)
  - [Things to keep in mind](#things-to-keep-in-mind)
- [How the comparison works](#how-the-comparison-works)
  - [Step 1: List the files in each folder](#step-1-list-the-files-in-each-folder)
  - [Step 2: Decide what counts as a match](#step-2-decide-what-counts-as-a-match)
  - [Step 3: Look for each file in the other folder](#step-3-look-for-each-file-in-the-other-folder)
  - [Step 4: Add up the results for each folder](#step-4-add-up-the-results-for-each-folder)
  - [Step 5: Look for possible duplicates](#step-5-look-for-possible-duplicates)
  - [What it can't tell you](#what-it-cant-tell-you)
- [Save a report](#save-a-report)
  - [Copy, move or delete files with R](#copy-move-or-delete-files-with-r)
- [If it doesn't open](#if-it-doesnt-open)
- [For anyone changing the code](#for-anyone-changing-the-code)

## What you need

- A Windows computer with Anaconda (or Miniconda) installed.
- [Git for Windows](https://git-scm.com/download/win), if you want to get updates or send changes. The standard choices in the installer are fine.

## Set it up

There are two ways to get Folder Compare. Use Git if you can: it stays connected to GitHub, so it updates itself when you open it.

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

This gives you a plain copy that can't update itself, pull or push. To update it, you download it again.

1. On this page, click the green **Code** button, then **Download ZIP**.
2. Find the ZIP file in your Downloads folder. Right-click it and choose **Extract All**. This step matters: it won't run from inside the ZIP.
3. Open the new folder and double-click **Start Folder Compare**.
4. Windows may warn you about a file from the internet. If you're happy to go ahead, click **More info**, then **Run anyway**.

### When it opens

A black window opens first, then Folder Compare. Leave the black window open while you work. It closes by itself.

## Get updates and send changes

If you set it up with Git, **Start Folder Compare** gets the newest version from GitHub each time you open it. If you're offline, or you have changes of your own that clash, it opens the version you already have. It never overwrites or sends your changes.

You can also do it by hand, which shows what went wrong if an update didn't work. Close Folder Compare first, then open Command Prompt and go to the project folder:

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

`git status` lists the files you changed. Check that list before you go on, because this repo is public. Don't put photos, recordings or saved reports in this folder.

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

For exactly what it checks, see [How the comparison works](#how-the-comparison-works).

1. Use **Browse** to choose Folder A and Folder B. Subfolders are included. Your choices are remembered for next time. If you choose a folder on a network drive, the drive letter (like `M:`) is swapped for its full address (like `\\server\share`), so the path in your report means the same thing on every computer.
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

### Things to keep in mind

- A match means the file name and size are the same. That is strong evidence, but not proof, that two photos are identical. Cameras reuse names like RCNX0001.JPG. Don't delete photos based on this tool alone.
- **Take care with .wav files.** Recorders often name files by date and time, and recordings of the same length are usually the same size. Two recorders on the same schedule can make different recordings that look like a match. For sound, **Same folder path, file name and size** is the safer choice, and folders listed as possible duplicates may just be two recorders on the same schedule.
- If a photo is in A twice and in B once, it counts as found, not missing.
- A photo that was renamed or edited will show as missing.
- Shortcut links to other folders and the Recycle Bin are not compared. They are listed in the Skipped tab.

## How the comparison works

This is what happens, step by step, when you press **Compare**.

### Step 1: List the files in each folder

Folder Compare goes through Folder A and every subfolder inside it, then does the same for Folder B. For each file, Windows tells it the **name**, the **size in bytes** and **which folder it is in**. Those are the only things it uses. It does not open the file, so it never looks at the picture, listens to the sound, or reads the date taken or the camera details. It doesn't use the "date modified" either, because copying can change that.

Only files of the type you chose are kept. For **Photos**, that means names ending in .jpg, .jpeg or .png. Everything else is ignored and not counted.

Some things are left out and listed in the **Skipped** tab instead:

- files and folders that Windows won't let it read
- links that point to another place, so nothing is counted twice
- the Recycle Bin

### Step 2: Decide what counts as a match

Capital letters don't matter in either choice, so `RCNX0001.JPG` and `rcnx0001.jpg` are the same name. Sizes must be exactly the same, down to the byte.

| Match by | Two files match when |
| --- | --- |
| **File name and size, ignoring folder names** | The name and the size are the same. They can be in any subfolder. |
| **Same folder path, file name and size** | The name, the size **and** the subfolder are the same. The subfolder is counted from the folder you chose, so `D:\Card\Site 1` and `E:\Archive\Site 1` are the same if you chose `D:\Card` and `E:\Archive`. |

### Step 3: Look for each file in the other folder

For every file in A, it checks whether B has at least one match. If not, the file is **missing from B**. Then it does the same for every file in B, looking in A.

It only asks "is there a match?", not "how many?". If A has three copies of a photo and B has one, all three count as found.

**An example.** Suppose the two folders contain:

| Folder A | Folder B |
| --- | --- |
| `Site 1\RCNX0001.JPG`, 2,000,000 bytes | `Site 1\RCNX0001.JPG`, 2,000,000 bytes |
| `Site 1\RCNX0002.JPG`, 2,100,000 bytes | `Site 1 checked\RCNX0002.JPG`, 2,100,000 bytes |
| `Site 1\RCNX0003.JPG`, 1,900,000 bytes | `Site 1\RCNX0003.JPG`, 1,500,000 bytes |
| `Site 1\RCNX0004.JPG`, 2,200,000 bytes | |

Here is what happens to each photo in A:

| Photo in A | Ignoring folder names | Same folder path | Why |
| --- | --- | --- | --- |
| `RCNX0001.JPG` | Found | Found | Same name, size and folder. |
| `RCNX0002.JPG` | Found | Missing | Same name and size, but the folder was renamed. |
| `RCNX0003.JPG` | Missing | Missing | Same name, but a different size. It could be a different photo, an edited one, or a copy that didn't finish. |
| `RCNX0004.JPG` | Missing | Missing | Nothing in B has that name. |

### Step 4: Add up the results for each folder

Missing files are grouped by the folder they are in. "12 of 1,200 missing" counts only the files directly in that folder, not the ones in its subfolders, which have their own lines. A folder where every file was found is hidden and added to the "fully matched" count.

### Step 5: Look for possible duplicates

This step looks inside A on its own, then inside B on its own. It compares every pair of folders and lists the ones that share 10 or more files with the same name and size. It always ignores folder names, whichever way you chose to match. It never compares A with B, because that is what the other tabs are for.

The PDF report counts duplicates differently. It counts every file that is stored more than once, even if two folders share only one. It leaves out empty files.

### What it can't tell you

Because it doesn't open the files, it can be wrong in two ways:

- **It can say two files match when they are different.** They would need exactly the same name and size. This is unlikely for photos, because photo sizes vary a lot. It is much more likely for .wav files, as explained above.
- **It can say a file is missing when it isn't.** This happens if the copy was renamed, edited, resized or converted.

A damaged copy that kept its original size would also count as a match. To be certain that two files are identical, their contents have to be compared. The R script that comes with a [saved report](#save-a-report) does that before it deletes anything.

## Save a report

**Copy results** copies a text summary that you can paste into an email or document. For something fuller, save a report.

Press **Save report** and choose where to put it. Folder Compare makes a new folder there, named with the date and time, and opens it. It won't save inside either folder you compared. The new folder has three files:

| File | What it's for |
| --- | --- |
| **Report.pdf** | A summary to read or share: results, totals, what is in each folder, files by year, and likely duplicates. |
| **File list.csv** | Every file in both folders, with its full file path, result, size, year and where its match is. Open it in Excel or R and filter the columns. |
| **Copy move or delete files.R** | An R script that acts on the files in the list. See below. |

Excel can only show 1,048,576 rows. If your list is longer, use R to read it. The PDF can only show Western letters, so other alphabets appear as question marks. The CSV shows them all.

Reports contain your folder and file names. Check that you're happy to share those before you send one or put it on GitHub.

### Copy, move or delete files with R

**Be careful with this part: it changes your files, and deleted files do not go to the Recycle Bin.** You need R and RStudio, but no packages.

1. Open **Copy move or delete files.R** in RStudio.
2. In Step 1 of the script, choose what to do (`"copy"`, `"move"` or `"delete"`), whether to take files from folder A or B, where to put them, and which files. You can choose all the missing files, all the matched files, whole subfolders, or files by name.
3. Click **Source**. The script starts in practice mode, so it only lists what it would do.
4. If the list is right, change `practice` to `FALSE` and click **Source** again. To move or delete, you also have to type the word MOVE or DELETE.

As it comes, the script is set to copy the files missing from B into B, in the same subfolders.

It has some protections built in:

- It never replaces a file that is already there.
- Before deleting a file, it opens it and checks that another copy with exactly the same contents exists in A or B. If there isn't one, the file is kept. You can turn this off with `must_have_copy`, but then it can delete your only copy.
- When moving, it checks the new copy is identical before removing the original.
- It skips files that have changed since the comparison.
- It saves a record of what it did next to the report.

Checking contents means reading whole files, so it can be slow on a network drive. Try it on a small folder first, and make sure important files are backed up.

## If it doesn't open

The black window stays open and says what went wrong. The most common causes are running it from inside the ZIP file (use **Extract All** first) and Anaconda being installed in an unusual place.

## For anyone changing the code

`compare.py` does the comparing, `folder_compare.py` is the window, `report.py` saves the report files (using `pdf_writer.py` for the PDF and `r_template.R` for the R script), and the tests are in `tests`. It uses only Python's standard library. To run the tests:

```
python -m unittest discover -s tests
```

GitHub also runs them on Windows each time the code changes.
