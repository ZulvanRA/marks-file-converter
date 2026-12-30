# Marks - File Converter

Turn PDF, Word, Excel, PowerPoint, web pages, e-books, notebooks, photos and scans into Markdown, PDF, Word, Excel or images. Everything stays on your computer.

**[Download for Windows](https://github.com/ZulvanRA/marks-file-converter/releases/latest)**

![The Home page of Marks](docs/marks-home.png)

## Install

1. Open the link above on a Windows PC and download `Marks-Setup-<version>.exe`. Marks does not run on phones.
2. Open the file. The installer is not signed, so Windows may show "Windows protected your PC". If you downloaded it from this page and want to go on, choose *More info*, then *Run anyway*.
3. Choose where to install it. *Browse* lets you pick another drive, for example `D:\Marks`. Folders such as `C:\Program Files` do not work, because Marks is installed for your account only.
4. Remove it in Windows Settings, under Apps.

To move an installed Marks, run the installer again and pick another folder. Your documents stay where they are; move them separately (see [Where documents are](#where-documents-are)).

Marks keeps the results in a Library you can read, search and correct.

## Use

- **Add**: drop files or folders on the window, use *Add files*, or paste a screenshot with `Ctrl+V`.
- **Folders**: *Convert a folder*, or a dropped folder, keeps its subfolders in the Library. Folders can be renamed and moved.
- **Turn into**: choose Markdown, PDF, Word or Excel on Home, or Page images in the menu beside them, or with the arrow next to *Add files* on any page, before adding files, or use *Turn into* on a document. A Markdown document with your corrections can become PDF, Word, Excel or images too.
- **Make a PDF**: Marks first shows the files you added. Add more files or photos, change the order, and make one PDF or separate ones. Existing PDFs can go in too.
- **Image to text** (in the menu on Home): open, drop or paste a picture, highlight the words you need, and copy them. Each highlight gets its own field, or all share one. QR codes and barcodes are read too. Nothing is saved.
- **Compress** (in the menu on Home): make a PDF, JPG, PNG, WebP or BMP smaller. Pick one of three levels, compare it with the original, and save it as a new file. Text and links in a PDF stay as they are.
- **Open a folder**: look at the documents in any folder of the computer. Marks copies and changes nothing there.
- **Read**: contents, `Ctrl+F` to find, text size (the same for all documents), *Copy Markdown*, *Export* as web page or PDF.
- **Compare**: the original PDF or picture next to its Markdown. Word and PowerPoint originals show here when Microsoft Office is installed. Excel originals open in their own app.
- **Edit**: `Ctrl+E`, save with `Ctrl+S`. Marks asks before it closes with unsaved text.
- **Earlier versions** (in the menu of a document): bring back the text and pictures that *Convert again* replaced.
- **PDF pages**: find words with `Ctrl+F`, and select and copy the text.
- **Search** all documents with `Ctrl+K`, also inside PDF, Word, Excel and PowerPoint files. Close or open the sidebar with `Ctrl+B`.
- **Window** (in Settings): *Borderless* (the default) has a slim bar in the colour of Marks. Drag it to move the window, double-click it to maximize. *Windowed* has the title bar of Windows.

## Where documents are

`C:\Users\<you>\Marks`, as ordinary files (change it in Settings):

    Report.md            the Markdown
    Report_files\        pictures, a copy of the original, mark.json, backups

Uninstalling Marks leaves this folder alone. Settings are in `%APPDATA%\Marks`, with a copy of the text of other documents for the search (`search`). If the folder is on a drive that is not connected, Marks says so and waits.

## Limits

- Text recognition makes mistakes. Compare names and numbers with the original. Handwriting is not tested.
- The structure of a PDF (headings, reading order, tables) is a guess. Check important documents.
- Left out: Word headers, footers and comments (without a warning); equations and charts (with a warning).
- PDF from Word, Excel and PowerPoint files uses the installed Microsoft Office. Without Office the layout is simpler, and old types (`.doc`, `.ppt`, `.rtf`) cannot be converted.
- Word files made from PDF, PowerPoint and other types can be edited, but their layout is simpler than the original.
- Compress takes one file at a time. PDFs with a digital signature or a password are refused. PDFs with mostly text hardly get smaller.
- Excel holds only the tables Marks finds. Amounts such as `Rp 1.250.000` become numbers. A number that can be read in two ways, such as `12.750`, becomes one only if the rest of its column makes it clear, and stays text otherwise.
- `.doc`, `.ppt` and `.rtf` must be saved as `.docx` or `.pptx` before they can become Markdown.
- Pictures and data that a document links to on the internet or in other files are not loaded, so that nobody can see that you opened it. They are missing in the PDF, and a note says so.
- The stored original of a document opens in Protected View in Office, because Marks cannot know who made it. Choose *Enable Editing* if you trust it.
- Files whose content does not match their name, such as a web page named `.doc` or `.xls`, are refused.
- Other PDFs are printed by Microsoft Edge.

- Scanned PDFs have no text to find, select or search. Turn them into Markdown first.
- Pictures of a Markdown file come along when they are in the same folder and you add the folder, or both together. Otherwise Marks says that they are missing.
- Backups made before version 1.7 may miss pictures that were replaced.

## Develop

How Marks works inside, step by step: [Program guide](docs/program-guide.md) (written for version 1.7.5).

    py -3.13 -m venv .venv ; .venv\Scripts\pip install -r requirements-dev.txt
    npm --prefix ui install
    npm --prefix ui run build
    .venv\Scripts\python -m marks                 # the app
    .venv\Scripts\python -m marks --serve 8765    # without a window, prints an address
    .venv\Scripts\python -m pytest
    .\build.ps1                                   # dist\Marks-Setup-<version>.exe (needs Inno Setup 6)

## License

Marks is free software under the GNU Affero General Public License 3.0 (`LICENSE`). The PDF engine, PyMuPDF, requires this.

If you give Marks to others, also for free, offer them its source code under the same license. The address of the source code stands in `__source__` in `marks/__init__.py`, and Settings links to it. Change it if you publish your own version. The parts of Marks and their licenses are in `packaging/THIRD-PARTY.md` and, with full texts, under Settings, Licenses.
