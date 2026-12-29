# Marks

A Windows app that turns PDF, Word, Excel, PowerPoint, web pages, e-books, notebooks, photos and scans into Markdown, PDF, Word, Excel or images, and keeps the results in a Library you can read, search and correct. Everything runs on this computer.

## Use

- **Add**: drop files or folders on the window, use *Add files*, or paste a screenshot with `Ctrl+V`.
- **Turn into**: choose Markdown, PDF, Word or Excel on Home, or Page images in the menu beside them, or with the arrow next to *Add files* on any page, before adding files, or use *Turn into* on a document.
- **Make a PDF**: Marks first shows the files you added. Add more files or photos, change the order, and make one PDF or separate ones. Existing PDFs can go in too.
- **Image to text** (in the menu on Home): open, drop or paste a picture, highlight the words you need, and copy them. Each highlight gets its own field, or all share one. QR codes and barcodes are read too. Nothing is saved.
- **Compress** (in the menu on Home): make a PDF, JPG, PNG, WebP or BMP smaller. Pick one of three levels, compare it with the original, and save it as a new file. Text and links in a PDF stay as they are.
- **Open a folder**: look at the documents in any folder of the computer. Marks copies and changes nothing there.
- **Read**: contents, `Ctrl+F` to find, text size (the same for all documents), *Copy Markdown*, *Export* as web page or PDF.
- **Compare**: the original PDF or picture next to its Markdown. Word and PowerPoint originals show here when Microsoft Office is installed. Excel originals open in their own app.
- **Edit**: `Ctrl+E`, save with `Ctrl+S`.
- **Search** all documents with `Ctrl+K`. Close or open the sidebar with `Ctrl+B`.
- **Window** (in Settings): *Borderless* (the default) has a slim bar in the colour of Marks. Drag it to move the window, double-click it to maximize. *Windowed* has the title bar of Windows.

## Where documents are

`C:\Users\<you>\Marks`, as ordinary files (change it in Settings):

    Report.md            the Markdown
    Report_files\        pictures, a copy of the original, mark.json, backups

Uninstalling Marks leaves this folder alone. Settings are in `%APPDATA%\Marks`.

## Limits

- Text recognition makes mistakes. Compare names and numbers with the original. Handwriting is not tested.
- The structure of a PDF (headings, reading order, tables) is a guess. Check important documents.
- Left out: Word headers, footers and comments (without a warning); equations and charts (with a warning).
- PDF from Word, Excel and PowerPoint files uses the installed Microsoft Office. Without Office the layout is simpler, and old types (`.doc`, `.ppt`, `.rtf`) cannot be converted.
- Word files made from PDF, PowerPoint and other types can be edited, but their layout is simpler than the original.
- Compress takes one file at a time. PDFs with a digital signature or a password are refused. PDFs with mostly text hardly get smaller.
- Excel holds only the tables Marks finds. Numbers that can be read in two ways, such as `12.750`, stay text.
- `.doc`, `.ppt` and `.rtf` must be saved as `.docx` or `.pptx` before they can become Markdown.
- Other PDFs are printed by Microsoft Edge.

## Develop

    py -3.13 -m venv .venv ; .venv\Scripts\pip install -r requirements-dev.txt
    npm --prefix ui install
    npm --prefix ui run build
    .venv\Scripts\python -m marks                 # the app
    .venv\Scripts\python -m marks --serve 8765    # without a window, prints an address
    .venv\Scripts\python -m pytest
    .\build.ps1                                   # dist\Marks-Setup-1.6.2.exe (needs Inno Setup 6)

The Satoshi font files are not in git, because their license does not allow passing them on. Download them from fontshare.com and put `Satoshi-Variable.woff2` and `Satoshi-VariableItalic.woff2` in `ui/src/fonts`.

## Before sharing Marks

PyMuPDF is licensed under AGPL-3.0. Giving Marks to others means offering its source code under the same terms, or buying a commercial license from Artifex. See `packaging/THIRD-PARTY.md`.
