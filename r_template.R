# Copy, move or delete files after a folder comparison
#
# Folder Compare made this script. Folder Compare itself never changes your files,
# but THIS SCRIPT CAN. It starts in practice mode, which only shows what would happen.
#
# How to use it
#   1. Open it in RStudio and change the settings in Step 1.
#   2. Click Source. Read what it says it would do.
#   3. If that is right, change practice to FALSE in Step 2 and click Source again.
#
# It never replaces a file that already exists. Deleted files do NOT go to the
# Recycle Bin, so they can't be brought back. Nothing needs to be installed.


# ---- The two folders you compared (filled in for you) ------------------------------

folder_a  <- @FOLDER_A@
folder_b  <- @FOLDER_B@
file_list <- @FILE_LIST@


# ---- Step 1: Choose what to do -----------------------------------------------------

action <- "copy"          # "copy", "move" or "delete"
from   <- "A"             # take files from folder "A" or "B"
to     <- folder_b        # where to copy or move them (not used for delete)
                          # or any other place, like "D:/Photos to check"

which_files <- "missing"  # "missing" = files that were not found in the other folder
                          # "matched" = files that were found in the other folder
                          # "all"     = everything, including types you didn't compare

in_folders <- c()         # only look in these subfolders. Leave as c() for all of them.
                          # Example: c("Unit 1/Site 02", "Unit 3")

only_files <- c()         # or name exact files, and the two settings above are ignored.
                          # Example: c("Unit 1/Site 02/RCNX0001.JPG")

# Use / between folder names, not \. Start from inside folder A or B.


# ---- Step 2: Practice first --------------------------------------------------------

practice <- TRUE          # TRUE = only show what would happen. FALSE = really do it.

must_have_copy <- TRUE    # When deleting, first check that another copy with exactly
                          # the same contents exists in A or B. Files without one are
                          # kept. FALSE deletes them even if they are the only copy!


# ---- You don't need to change anything below here ----------------------------------

expected_files  <- @FILE_COUNT@
folders_overlap <- @OVERLAP@

change_files <- function() {
  say <- function(...) cat(..., "\n", sep = "")
  number <- function(x) format(x, big.mark = ",", scientific = FALSE, trim = TRUE)
  on_windows <- .Platform$OS.type == "windows"
  tidy <- function(x) {
    x <- as.character(x)
    if (on_windows) x <- gsub("\\", "/", x, fixed = TRUE)
    x <- sub("/+$", "", x)
    bad <- is.na(x) | x %in% c("", ".") | grepl("^(/|~|[A-Za-z]:)|(^|/)\\.\\.?(/|$)", x)
    if (any(bad)) {
      stop("Start file and folder names from inside folder ", from,
           ", like \"Unit 1/Site 02\". This one won't work: ", x[bad][1], call. = FALSE)
    }
    x
  }
  real_path <- function(x) {
    x <- normalizePath(x, winslash = "/", mustWork = FALSE)
    if (on_windows) tolower(x) else x
  }

  # ---- Check the settings
  if (!isTRUE(action %in% c("copy", "move", "delete"))) {
    stop("action must be \"copy\", \"move\" or \"delete\".", call. = FALSE)
  }
  if (!isTRUE(from %in% c("A", "B"))) stop("from must be \"A\" or \"B\".", call. = FALSE)
  if (!isTRUE(which_files %in% c("missing", "matched", "all"))) {
    stop("which_files must be \"missing\", \"matched\" or \"all\".", call. = FALSE)
  }
  if (!is.logical(practice) || length(practice) != 1 || is.na(practice) ||
      !is.logical(must_have_copy) || length(must_have_copy) != 1 || is.na(must_have_copy)) {
    stop("practice and must_have_copy must be TRUE or FALSE.", call. = FALSE)
  }
  if (folders_overlap && action != "copy") {
    stop("Folders A and B are the same, or one is inside the other, so moving or deleting ",
         "isn't safe. Compare two separate folders first.", call. = FALSE)
  }
  root <- if (from == "A") folder_a else folder_b
  if (!dir.exists(root)) stop("This folder can't be found: ", root, call. = FALSE)
  if (!file.exists(file_list)) {
    stop("The file list can't be found. If you moved it, change file_list near the top: ",
         file_list, call. = FALSE)
  }
  if (action != "delete") {
    if (!is.character(to) || length(to) != 1 || is.na(to) || to == "") {
      stop("to must be one folder.", call. = FALSE)
    }
    if (real_path(to) == real_path(root)) {
      stop("to is the same folder that the files are coming from. Change from or to.",
           call. = FALSE)
    }
  }

  # ---- Read the file list
  listed <- read.csv(file_list, encoding = "UTF-8", colClasses = "character",
                     na.strings = character(), check.names = FALSE)
  names(listed)[1] <- "Folder"
  if (nrow(listed) != expected_files) {
    stop("The file list has ", number(nrow(listed)), " files but should have ",
         number(expected_files), ". It may have been changed or cut short in Excel. ",
         "Save a new report from Folder Compare.", call. = FALSE)
  }
  subfolder <- listed$Subfolder
  if (on_windows) subfolder <- gsub("\\", "/", subfolder, fixed = TRUE)
  listed$path <- ifelse(subfolder == "", listed$File, paste0(subfolder, "/", listed$File))
  listed$size <- as.numeric(listed$Size_bytes)
  listed$full <- file.path(ifelse(listed$Folder == "A", folder_a, folder_b), listed$path)
  mine <- listed[listed$Folder == from, ]

  # ---- Choose the files
  whole_folders <- FALSE
  if (length(only_files) > 0) {
    paths <- tidy(only_files)
  } else {
    folders <- if (length(in_folders) > 0) tidy(in_folders) else character()
    for (folder in folders) {
      if (!dir.exists(file.path(root, folder))) {
        stop("There is no folder called \"", folder, "\" in folder ", from, ".", call. = FALSE)
      }
    }
    if (which_files == "all") {
      if (length(folders) == 0 && action != "copy") {
        stop("To ", action, " everything, name the subfolders in in_folders.", call. = FALSE)
      }
      whole_folders <- length(folders) > 0
      look_in <- if (whole_folders) folders else ""
      paths <- unlist(lapply(look_in, function(folder) {
        inside <- list.files(if (folder == "") root else file.path(root, folder),
                             recursive = TRUE, all.files = TRUE)
        if (folder == "" || length(inside) == 0) inside else paste0(folder, "/", inside)
      }))
    } else {
      wanted <- mine$Missing == (if (which_files == "missing") "Yes" else "No")
      if (length(folders) > 0) {
        inside <- lapply(folders, function(folder) {
          startsWith(tolower(mine$path), paste0(tolower(folder), "/"))
        })
        wanted <- wanted & Reduce(`|`, inside)
      }
      paths <- mine$path[wanted]
    }
  }
  paths <- unique(as.character(paths))
  if (length(paths) == 0) {
    say("No files match those settings, so there is nothing to do.")
    return(invisible(NULL))
  }

  full <- file.path(root, paths)
  size <- file.size(full)
  outcome <- rep("", length(paths))
  outcome[!file.exists(full)] <- "Skipped: the file is no longer there"
  outcome[outcome == "" & dir.exists(full)] <- "Skipped: this is a folder, so use in_folders"
  old_size <- mine$size[match(paths, mine$path)]
  outcome[outcome == "" & !is.na(old_size) & old_size != size] <-
    "Skipped: the file has changed since the comparison"
  # A link can point somewhere else entirely. Those files are left alone.
  base <- sub("/*$", "/", real_path(root))
  outcome[outcome == "" & !startsWith(real_path(full), base)] <-
    "Skipped: reached through a link to somewhere else"

  target <- rep("", length(paths))
  other_copies <- vector("list", length(paths))
  if (action != "delete") {
    target <- file.path(to, paths)
    outcome[outcome == "" & file.exists(target)] <- "Skipped: already there"
  } else if (must_have_copy) {
    # Any file with the same name and size could be a copy, except ones being deleted.
    going <- listed$Folder == from & tolower(listed$path) %in% tolower(paths)
    staying <- listed[!going, ]
    label <- function(name, size) sprintf("%s|%.0f", tolower(name), size)
    copies <- label(staying$File, staying$size)
    wanted <- label(basename(paths), size)
    useful <- copies %in% wanted
    by_label <- split(staying$full[useful], copies[useful])
    other_copies <- unname(by_label[wanted])
    # The comparison may also have found a copy under a different name.
    found <- mine$Found_in_other_folder[match(paths, mine$path)]
    if (on_windows) found <- gsub("\\", "/", found, fixed = TRUE)
    for (i in which(!is.na(found) & found != "")) {
      other_copies[[i]] <- unique(c(other_copies[[i]], found[i]))
    }
    no_copy <- vapply(other_copies, length, 1L) == 0
    outcome[outcome == "" & no_copy] <- "Kept: no other copy was found"
  }

  # ---- Say what will happen
  ready <- which(outcome == "")
  word <- c(copy = "copied", move = "moved", delete = "deleted")[[action]]
  say("")
  say("Action:  ", action, " files from folder ", from, " (", root, ")")
  if (action != "delete") say("To:      ", to)
  say("Files to be ", word, ": ", number(length(ready)), " (",
      number(round(sum(size[ready]) / 1e9, 2)), " GB)")
  for (i in head(ready, 10)) say("  ", paths[i])
  if (length(ready) > 10) say("  ... and ", number(length(ready) - 10), " more")
  left <- table(outcome[outcome != ""])
  for (reason in names(left)) say(reason, ": ", number(left[[reason]]))
  if (action == "delete" && must_have_copy && length(ready) > 0) {
    say("Before deleting each file, its contents are checked against the other copy.")
  }
  if (action == "delete" && !must_have_copy) {
    say("WARNING: must_have_copy is FALSE, so files are deleted even if they are the only copy.")
  }
  if (practice) {
    say("")
    say("This was only practice. Nothing was changed.")
    say("To really do it, change practice to FALSE and click Source again.")
    return(invisible(data.frame(File = paths, Outcome = ifelse(outcome == "",
                                paste("Would be", word), outcome))))
  }
  if (length(ready) == 0) return(invisible(NULL))

  if (action != "copy") {
    check <- toupper(action)
    answer <- readline(paste0("Type ", check, " and press Enter to go ahead: "))
    if (trimws(answer) != check) {
      say("Stopped. Nothing was changed.")
      return(invisible(NULL))
    }
  }

  # ---- Do it, keeping a record even if it is interrupted
  record <- file.path(dirname(file_list),
                      format(Sys.time(), paste0("Record of ", action, " %Y-%m-%d %H.%M.%S.csv")))
  outcome[ready] <- "Not reached"
  on.exit({
    write.csv(data.frame(Action = action, File = full, To = target, Outcome = outcome),
              record, row.names = FALSE, fileEncoding = "UTF-8")
    say("")
    done <- table(outcome)
    for (reason in names(done)) say(reason, ": ", number(done[[reason]]))
    say("A record was saved here: ", record)
  })

  same_contents <- function(one, two) {
    sums <- unname(suppressWarnings(tools::md5sum(c(one, two))))
    !anyNA(sums) && sums[1] == sums[2]
  }
  remove <- function(path) isTRUE(suppressWarnings(file.remove(path)))

  for (n in seq_along(ready)) {
    i <- ready[n]
    if (n %% 100 == 0) say(number(n), " of ", number(length(ready)), "...")
    if (action == "delete") {
      if (must_have_copy) {
        here <- real_path(full[i])
        safe <- FALSE
        for (copy in other_copies[[i]]) {
          if (file.exists(copy) && real_path(copy) != here && same_contents(full[i], copy)) {
            safe <- TRUE
            break
          }
        }
        if (!safe) {
          outcome[i] <- "Kept: the other copy has different contents or can't be read"
          next
        }
      }
      outcome[i] <- if (remove(full[i])) "Deleted" else "Failed: could not be deleted"
      next
    }

    dir.create(dirname(target[i]), recursive = TRUE, showWarnings = FALSE)
    if (file.exists(target[i])) {
      outcome[i] <- "Skipped: already there"
      next
    }
    copied <- isTRUE(suppressWarnings(
      file.copy(full[i], target[i], overwrite = FALSE, copy.date = TRUE)))
    good <- copied && isTRUE(file.size(target[i]) == size[i]) &&
      (action == "copy" || same_contents(full[i], target[i]))
    if (!good) {
      if (file.exists(target[i])) remove(target[i])  # only ever our own unfinished copy
      outcome[i] <- "Failed: could not be copied, so the original was left alone"
    } else if (action == "copy") {
      outcome[i] <- "Copied"
    } else {
      outcome[i] <- if (remove(full[i])) "Moved" else
        "Copied, but the original could not be removed"
    }
  }

  # When whole folders were moved or deleted, clear away the ones left empty.
  if (whole_folders && action != "copy") {
    for (folder in folders) {
      top <- file.path(root, folder)
      inside <- c(top, list.dirs(top, recursive = TRUE, full.names = TRUE))
      inside <- unique(inside)
      for (path in inside[order(-nchar(inside))]) {
        empty <- length(list.files(path, all.files = TRUE, no.. = TRUE)) == 0
        if (empty && startsWith(real_path(path), base)) unlink(path, recursive = TRUE)
      }
    }
  }
  invisible(data.frame(File = paths, Outcome = outcome))
}

change_files()
