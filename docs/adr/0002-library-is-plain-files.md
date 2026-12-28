# The Library is a folder of plain files, not a database

Every Mark is a `.md` file with a `_files` folder beside it that holds its original and details. Documents stay readable without Marks, and can be moved, backed up or edited with other tools. The price: Marks reads the folder again to list and search it, and must expect files to change underneath it, so saving checks that a file is still the version that was opened.
