# Marks

A Windows app that turns PDF, Word, Excel, PowerPoint, web pages, e-books, notebooks, photos and scans into Markdown, and keeps the results in a Library you can read, search and correct. Everything runs on this computer.

## Use

- **Add**: drop files or folders on the window, use *Add files*, or paste a screenshot with `Ctrl+V`.
- **Read**: contents, `Ctrl+F` to find, *Copy Markdown*, *Save as* web page or PDF.
- **Compare**: the original PDF or picture next to its Markdown. Word, Excel and PowerPoint originals open in their own app.
- **Edit**: `Ctrl+E`, save with `Ctrl+S`.
- **Needs review**: pages read from scans and content that may be missing. Select *Mark as reviewed* when a page is checked.
- **Search** all documents with `Ctrl+K`.

## Where documents are

`C:\Users\<you>\Marks`, as ordinary files (change it in Settings):

    Report.md            the Markdown
    Report_files\        pictures, a copy of the original, mark.json, backups

Uninstalling Marks leaves this folder alone. Settings are in `%APPDATA%\Marks`.

## Limits

- Text recognition makes mistakes. Compare names and numbers with the original. Handwriting is not tested.
- The structure of a PDF (headings, reading order, tables) is a guess. Check important documents.
- Left out: Word headers, footers and comments (without a warning); equations and charts (with a warning).
- `.doc`, `.ppt` and `.rtf` must be saved as `.docx` or `.pptx` first.
- Saving as PDF needs Microsoft Edge.

## Develop

    py -3.13 -m venv .venv ; .venv\Scripts\pip install -r requirements-dev.txt
    npm --prefix ui install
    npm --prefix ui run build
    .venv\Scripts\python -m marks                 # the app
    .venv\Scripts\python -m marks --serve 8765    # without a window, prints an address
    .venv\Scripts\python -m pytest
    .\build.ps1                                   # dist\Marks-Setup-1.0.0.exe (needs Inno Setup 6)

The Satoshi font files are not in git, because their license does not allow passing them on. Download them from fontshare.com and put `Satoshi-Variable.woff2` and `Satoshi-VariableItalic.woff2` in `ui/src/fonts`.

## Before sharing Marks

PyMuPDF is licensed under AGPL-3.0. Giving Marks to others means offering its source code under the same terms, or buying a commercial license from Artifex. See `packaging/THIRD-PARTY.md`.
