# How Marks File Converter works

**Version 1.7.5 · Windows desktop · Read-only source walkthrough**

Marks connects a React interface to a Python service running on the same computer. The service manages the Library, a folder of ordinary files. It sends slow document work to separate Python processes. The interface checks for progress and opens each result according to its path.

The easiest way to understand the program is to follow one document. Suppose you add `Report.pdf` as Markdown, correct a number, and then need a PDF again. **Which command you choose determines whether that correction appears in the output.**

| Command | What it reads | What it changes |
| --- | --- | --- |
| Add as Markdown | The supplied PDF | Creates `Report.md` and `Report_files/`, including a copy of the PDF. |
| Edit → Save | Your draft and the version you opened | Updates `Report.md`. The stored PDF stays unchanged. |
| Turn into PDF | The saved `Report.md` and available pictures | Opens PDF staging and creates a new Library document using the corrected content. |
| Export as PDF | A full rendering of the saved Mark in the reader | Asks for a destination and prints the rendered HTML with Edge. It bypasses the conversion queue. |
| Convert again | The stored copy of the original PDF | Backs up the current Markdown and replaces it with a fresh conversion. Your correction remains in the backup. |
| Earlier versions → Restore | The selected backup | Backs up the current text again, then restores the selected text. |

The example assumes a new file, an available Library and a successful conversion. A duplicate or naming conflict changes the result as described below.

**Jump to** [Architecture](#architecture) · [One conversion](#one-conversion) · [Formats](#formats) · [Storage and editing](#storage-and-editing) · [Reading and search](#reading-and-search) · [Image tools](#image-tools) · [Interface map](#interface-map) · [Route reference](#route-reference) · [Build and tests](#build-and-tests) · [Scope](#scope)

## Architecture

```mermaid
flowchart TD
    Host["Windows host · __main__.py and frame.py"] --> UI["WebView2 · React interface"]
    Host --> S["server.py · Service"]
    UI <-->|"Local HTTP via api.ts"| S
    S --> L["library.py · Library files"]
    S --> F["folders.py · Viewed folders"]
    S --> Q["conversions.py · Queue"]
    Q --> W["Conversion Engine"]
    W --> C["converter.py · Read as Markdown"]
    W --> T["targets.py · Make files"]
    T --> C
    T --> O["Office, Edge and document libraries"]
    Q -->|"Commit completed result"| L
    S --> A["Preview, index, scan and compression"]
    A --> E["Four independent Engine instances"]
    S --> X["export.py · Save rendered HTML or PDF"]
    S --> N["Native dialogs and window controls"]
```

**Three kinds of work share the same window.** Opening a Mark or saving an edit calls the service directly. Adding a document returns a conversion ID and lets the queue finish in the background. Preview, search indexing, Image to text and Compress each have their own worker access. They can keep working while a conversion runs.

### Startup and shutdown

1. `packaging/start.py` calls the same `main()` as `python -m marks`. The desktop path prepares multiprocessing and checks the Windows mutex `Local\MarksApp`. A second launch tries to bring the existing window forward.
2. `Service.__init__` loads settings, resolves the Library, constructs the conversion queue and search index, and initializes preview, scan and compression state. The queue and index start background threads. Each `Engine` starts a child process only when it receives work.
3. `serve()` starts a threaded Bottle server on `127.0.0.1`. The desktop version asks Windows for an available port and opens a pywebview window. The initial URL carries a session token and display hints for theme, border and sidebar.
4. The root response sets an HTTP-only, strict same-site cookie. `App.tsx` reads the display hints when the module loads. `main.tsx` clears the query string and mounts React. The first `GET /api/state` supplies the document list, folders, recents, settings, available formats, open folders and conversions.
5. On close, the host checks the unsaved flag and active conversions, asking for confirmation where needed. `Service.close()` closes the five engines and clears staging and preview storage. The Library and settings remain on disk.

The development mode `python -m marks --serve PORT` prints a local URL and skips the desktop window. `MARKS_DATA` can redirect app data. This mode also accepts `MARKS_TOKEN`. Native folder and save dialogs are unavailable in this mode. The server still expects a built interface in `marks/ui/`.

**Source trail** · `marks/__main__.py:10-102` · `marks/server.py:41-120` · `marks/server.py:157-168` · `marks/server.py:839-852` · `ui/src/main.tsx:1-12` · `ui/src/App.tsx:22-89`

### How the two sides communicate

`ui/src/api.ts` defines the data types and wraps `fetch`. Small requests use JSON. File uploads use multipart form data. Browser image elements request binary files by URL. The service checks the loopback host and session token or cookie before dispatch. Non-GET requests also require `X-Marks: 1`. The API wrapper returns JSON and maps edit conflicts to 409, invalid inputs and Library errors to 400, and operating system errors to 500. The UI uses `ApiError` to distinguish a conflict from a general failure.

| Identifier | Example | Used for |
| --- | --- | --- |
| Document ID | `School/Report.md` | Path relative to the current Library, with forward slashes. It changes when the file moves. |
| Folder result | `folder:School/Report pages` | Directs the UI to a folder after a multi-image conversion. |
| Conversion ID | Generated UUID string | Tracks one attempt in the current queue. The `mark` field later points to the result or an existing duplicate. |
| Viewed folder | `{root, path}` | A registered folder key and a relative path. An empty `root` refers to the Library. |
| Preview or tool key | Generated by the service | Locates pages, temporary images or compression results within this session. |
| Edit version | Digest of the Markdown file bytes | Lets `Library.correct()` detect a change since the reader loaded the file. |

A frequent source of confusion is the word **Mark**. Only Markdown conversion creates a Mark. The API field `state.marks` also includes ordinary Library documents. A Mark made from a PDF can have `type = "pdf"` and an ID ending in `.md`. `viewOf()` uses the ID to choose the screen.

## One conversion

### From a dropped PDF to a readable Mark

```mermaid
sequenceDiagram
    participant U as React
    participant S as Local service
    participant Q as Conversion queue
    participant W as Worker process
    participant L as Library
    U->>S: POST /api/add with Report.pdf and target markdown
    S->>Q: add, stage bytes, calculate digest, enqueue
    Q-->>S: Conversion ID
    S-->>U: Conversion ID
    Q->>L: find_original by digest
    alt Existing Mark found
        Q->>Q: Set duplicate and reference existing Mark
    else New content
        Q->>W: Engine.run with staged path and target
        W-->>Q: Progress, then Markdown, images and reviews
        Q->>L: add and link assets
        L-->>Q: Report.md
        Q->>Q: Set done and remove staging files
        Q->>S: Remember result in recents
    end
    U->>S: GET /api/conversions while active
    S-->>U: Status, message and result ID
    U->>S: GET /api/state after observed completion
    U->>S: GET /api/mark when opened
```

The polling loop can overlap the entire conversion. The upload response only acknowledges that the server staged the input. A later status tells the interface whether the conversion succeeded.

### Where the input comes from

- **Add, drop or paste.** `App.tsx` routes incoming files to the active tool or draft. Normal additions use the selected target and current Library folder. `api.ts` walks dropped folders, keeps relative subfolders, filters hidden and temporary names through `isHidden()` and matches Markdown image links against files supplied together. Multi-file additions are filtered against the server's target list. A single non-PDF input can reach the worker for a format-specific error.
- **Turn into.** For a file already visible to Marks, the UI sends `root`, `path` and `target`. The server resolves the file and stages a copy. A Library file normally produces a sibling. A viewed-folder file normally produces a result at the Library root.
- **PDF staging.** `Stage.tsx` keeps an ordered draft in React until the user confirms. One PDF uses `/api/combine` even for a single non-PDF input. Its `order` mixes uploaded file indexes and existing file references. Separate PDFs use individual add or convert requests and skip inputs already in PDF format. A single existing PDF alone cannot start a merge.
- **Convert again.** `Conversions.again()` stages the stored original and any accompanying Markdown pictures, forces the Markdown target and records which Mark to replace. It does not reread the external path the user originally selected.

**Source trail** · `ui/src/App.tsx:92-189` · `ui/src/App.tsx:214-231` · `ui/src/api.ts:64-120` · `ui/src/Stage.tsx:47-96` · `marks/server.py:296-311` · `marks/server.py:376-415` · `marks/conversions.py:29-91`

### Queue, progress and recovery

The queue is an in-memory dictionary. One thread takes the first queued item, marks it `converting` and calls `_convert()`. A normal Markdown conversion checks the input's SHA-256 against stored metadata across the Library. The digest covers the main file bytes. Attached picture bytes do not contribute to it. An existing match ends in `duplicate` unless the request was forced.

| State | Meaning and next action |
| --- | --- |
| `queued` | Waiting for the conversion thread. Stop can end it before work starts. |
| `converting` | The worker is preparing or processing the file. Progress messages update the tray. |
| `done` | The Library has accepted the output. The queue removes the staged input and reports the result ID. |
| `duplicate` | An existing Mark matches. Open follows that ID. Add anyway retries with duplicate checking bypassed. |
| `stopped` | A waiting item was cancelled or the running worker was stopped. Convert can reuse its staged input. |
| `failed` | The message describes the error. The backend supports retry while staged data exists. The tray offers Edit files for failed or stopped PDF drafts it remembers. |

`App.tsx` polls after submission and every 500 ms while work is active. When it sees an active item finish, it refreshes the full state. A tracked single success can open automatically if the user is still on Home. The tray clears an all-success list after eight seconds. Clear removes inactive entries and their remaining staging directories. The queue is lost on restart.

Each `Engine` serializes its own calls with a lock. A spawned child receives work over a multiprocessing pipe and sends `progress`, `helper`, `done` or `failed` messages. A stop request can terminate that child. A closed pipe becomes a readable error, and later work can start another child. Idle workers are released after 120 seconds. `gentle.py` lowers worker priority and limits model threads. The service has separate engines for conversions, previews, indexing, scanning and compression.

**Source trail** · `marks/conversions.py:93-196` · `marks/engine.py:10-135` · `marks/gentle.py:5-35` · `ui/src/App.tsx:93-111` · `ui/src/Tray.tsx:30-61`

## Formats

The service publishes `targets.TARGETS` to React. `Viewer.useTargets()` and the input selectors use it to offer actions. The backend checks the requested type again. Being listed means there is a conversion path, but a specific file can still fail because of its contents or a missing desktop application.

### How the program reads documents

`converter.convert()` chooses a reader by extension, checks the file, and builds a `Document` containing Markdown, image bytes keyed by filename, and review items. The reader can report progress as it goes. Repeated identical images share a stored name. Empty results raise `ConvertError`. Several other targets reuse this representation without creating a Markdown file in the Library.

| Inputs | How the reader obtains content | Location in `marks/converter.py` |
| --- | --- | --- |
| PDF | PyMuPDF and PyMuPDF4LLM analyze page layout, text, pictures and tables. Selected pages also go through OCR. | 347–605 |
| PNG, JPG, JPEG, WebP, BMP, TIF, TIFF | Pillow corrects orientation and places frames on in-memory PDF pages. The PDF reader then handles those pages. | 608–634 |
| DOCX, DOCM | Adjusts text boxes, converts with Mammoth to HTML and passes the result to the shared HTML reader. Recognized omissions such as equations can produce review notes. | 254–301 |
| HTML, HTM, XHTML, EPUB | Beautiful Soup and markdownify handle structure and table spans. EPUB follows the book's reading order and resolves packaged pictures. | 152–251, 304–339 |
| PPTX | Reads slide titles, grouped shapes, text, tables, pictures, some chart data and SmartArt, plus speaker notes. | 653–815 |
| XLSX, XLSM, XLS | openpyxl or xlrd reads sheets into tables. For modern workbooks the reader checks for formulas without cached results and can show the formula with a warning. | 820–949 |
| CSV, TSV | Honors a declared separator or TSV convention, otherwise scores delimiters by row consistency. Uneven rows get a warning. | 952–973 |
| TXT, LOG, MD, MARKDOWN | Decodes text. Markdown can carry embedded pictures or resolve locally supplied pictures. Missing local pictures can produce a warning. | 121–147, 978–1048 |
| JSON, XML, YAML, YML, IPYNB | Structured text becomes fenced code. Notebooks contribute saved cells, attachments and outputs without running the notebook. | 1051–1095 |

**Why a scan behaves differently from a text PDF.** `PageReader.needed()` checks for missing or unreliable text and large page images with little text. RapidOCR reads selected pages and can try rotations for poor results. Long images are read in strips. The converter retains a scan image, records warnings for uncertain output, and checks for possible lost text. Multi-page conversions insert `<!-- page 2 -->` style markers to connect Markdown sections to original pages. The PDF supplied by the user is unchanged.

**Pictures travel with Markdown.** Browser uploads pair files through `linkPictures()`. For documents the service can already access, `pictures_beside()` looks for a stored picture index or resolves relative links. `store_pictures()` creates a companion `.pictures/` directory when needed. Later, `Library._store()` rewrites the converter's temporary `marks-assets/` links to the saved Mark's actual picture folder.

### How the program writes each target

| Target | Processing path | Result |
| --- | --- | --- |
| Markdown | `engine.worker → converter.convert → Library.add` or `Library.replace` | Editable `.md`, linked pictures, metadata and a retained original for a new conversion. |
| PDF | `targets.to_pdf` uses direct image placement, EPUB layout, Office automation or HTML printing with Edge. | One `.pdf`. Combined files pass through `targets.combine`. |
| Word | `to_word` tries Word resave for eligible Word-family files. Otherwise it renders the converted content as cleaned HTML and `docx_writer.Writer` builds paragraphs, headings, numbered lists, tables, links and images. | Editable `.docx`. A reconstructed layout can differ from the original. |
| Excel | `to_excel` tries Excel resave for XLS, XLSB and ODS. The general path extracts tables from rendered content and builds a worksheet per nonempty table with openpyxl. | `.xlsx`. The table path fails if no tables are found. |
| Page images | `to_images` uses Pillow for picture frames. Other documents use PDF pages, with an intermediate PDF when necessary. | One PNG or a folder of numbered PNGs. |

The file-producing worker writes into the conversion's `out/` directory and returns notes. The queue sorts the files and hands them to `Library.add_files()`. This is why a Word conversion can use Markdown internally and still leave only a DOCX in the Library.

**Which inputs are offered?** In the rules below, *readers* means the extensions in the preceding input table. The additional Office-dependent group is DOC, RTF, ODT, PPT, ODP, ODS and XLSB. The source calls this group `OLD_FORMATS`.

| Target | Selection rule in version 1.7.5 |
| --- | --- |
| Markdown | All readers. The Library menu suppresses Markdown-to-Markdown for an existing `.md`. |
| PDF | All readers and the additional group, except PDF. Staging separately permits existing PDFs as merge parts. |
| Word | Readers plus DOC, RTF and ODT, excluding DOCX. |
| Excel | Readers plus XLSB and ODS, excluding XLSX, XLSM, TXT, LOG, JSON, XML, YAML and YML. |
| Images | Readers and the additional group, excluding PNG. |

### Where output fidelity comes from

- **Office documents.** `with_office()` uses Windows COM automation. `links.without_links()` prepares a temporary copy when it finds supported external references to remove. The Office paths set macro restrictions and manage application lifetimes. Word and Excel can report their process IDs for cancellation. PowerPoint uses a shared mutex and avoids force-closing a session the user may be using.
- **Fallbacks.** If Office reports a handled failure on a readable format, Marks can build a simpler result from extracted content. Inputs in `OLD_FORMATS` lack that reader and need the corresponding Office path. Ordinary HTML and text have dedicated printing paths. Other printable content can go through Markdown, HTML with embedded pictures, and headless Edge.
- **Combining PDFs.** Existing PDFs are inserted directly. Other parts first become temporary PDFs. PyMuPDF joins pages in draft order and adjusts bookmark page offsets. With several parts, each gets a top-level bookmark. A failed part can identify its filename in the error.
- **Tables.** The Excel writer uses the surrounding column to interpret separators. A value such as `12.750` may remain text when the intended number is unclear. Leading zeros are preserved in ambiguous identifiers, and strings beginning with `=` are explicitly written as text on this reconstruction path.

**Source trail** · `marks/converter.py:29-74` · `marks/converter.py:1100-1153` · `marks/targets.py:21-108` · `marks/targets.py:113-205` · `marks/targets.py:210-352` · `marks/targets.py:357-541` · `marks/links.py:24-48` · `marks/docx_writer.py:27-61` · `marks/export.py:45-81`

## Storage and editing

Marks separates the user's documents from app preferences and temporary work. The following example shows possible files after converting and then reconverting a document. Actual pictures, backups and extensions depend on the input.

```text
%USERPROFILE%\Marks\                 Default Library, configurable
  School\
    Report.md                        Editable text
    Report_files\
      mark.json                      Original name, digest, reviews and flags
      original.pdf                   Retained copy of the original input
      image-1.png                    An extracted picture, if present
      backup YYYY-MM-DD HH.MM.SS.md  Text saved before replacement or restore
    Report.docx                      Independent result of Turn into Word
    Report pages\
      Page 1.png
      Page 2.png

%APPDATA%\Marks\                     App data, overridable with MARKS_DATA
  settings.json                      Preferences, folder paths and recent IDs
  search\                            Rebuildable text copies for search
  incoming\<conversion-id>\          Staged inputs and temporary outputs
  previews\                          Office previews and temporary tool files
```

### What a Library operation changes

- **List and open.** `Library._walk_all()` reads the directory tree and skips hidden directories and companion folders paired with a Markdown file. A plain `.md` can be opened without metadata. Missing originals disable comparison and reconversion. File timestamps and sizes help the service reuse cached text.
- **Save.** `Reader.tsx` keeps an editing draft in React. `POST /api/mark/save` sends the ID, draft and original version. If the on-disk version differs, the server replies with 409 and the UI keeps the draft available to copy. Otherwise it writes UTF-8 via a temporary file and replacement, then returns a new version. A normal UTF-8 save creates no automatic history entry. Converting an older encoding to UTF-8 triggers a backup.
- **Reconvert and restore.** Replacement saves the current text first. If an incoming picture has the same name as an existing picture but different bytes, it receives another name. Older Markdown can still point to the older picture. Restore backs up the current text before it copies the selected version back. It does not restore an entire historical metadata record.
- **Move, rename and delete.** Moving a Mark also moves its companion folder. A rename updates picture references in the current Markdown and backups. The service updates recent IDs, non-Mark favorites and queued references. File collisions receive numbered names. Delete sends the selected document and its applicable companion folder, or a selected folder tree, to the Recycle Bin.
- **Favorites and recents.** Mark favorites live in `mark.json`. Other favorites live in `settings.json`. The service keeps up to 40 recent ID/time pairs and derives up to 20 recent results using opening, creation and modification times. Home shows up to eight.
- **Switch Library.** The service blocks switching during active conversions. It remembers recents and ordinary-file favorites by Library path. A missing chosen folder prompts the user to reconnect or choose a location. Choosing a Library changes which directory is used. It does not migrate documents.
- **Open a folder.** A viewed folder is a separate, read-only browsing context. The service remembers up to twelve roots. Opening it lists files in place. A conversion copies the selected input into staging and writes the result to the Library. The global Library search excludes viewed folders.

The search cache can contain extracted document text even though it lives outside the Library. Temporary preview and conversion directories are cleared on normal close and cleaned when those services initialize again.

**Source trail** · `marks/library.py:90-158` · `marks/library.py:162-267` · `marks/library.py:304-425` · `marks/library.py:441-542` · `marks/folders.py:17-61` · `marks/server.py:430-531` · `marks/server.py:566-591` · `marks/server.py:800-811` · `ui/src/Reader.tsx:49-110`

## Reading and search

### Which screen opens?

```mermaid
flowchart TD
    Select["Open a document or folder"] --> Kind{"What was selected?"}
    Kind -->|"Library .md"| R["Reader · GET /api/mark"]
    Kind -->|"Library folder"| ML["MarkList · current state"]
    Kind -->|"Viewed folder"| OF["Outside · GET /api/folder"]
    Kind -->|"Other document"| V["FileView · GET /api/view"]
    R -->|"Compare stored original"| V
    V --> P{"Preview result"}
    P -->|"pages"| Page["Page images with text overlays"]
    P -->|"markdown"| MD["Temporary Markdown preview"]
    P -->|"none"| Open["Message and external app option"]
    R --> Render["Markdown renderer"]
    MD --> Render
```

**Reader.** `GET /api/mark` returns text, version, review messages, backups and original details. The reader marks the document as opened and watches for changes to its summary timestamp. It preserves dirty drafts during a refresh. The Markdown renderer uses GitHub-flavored Markdown, parses raw HTML and sanitizes it. It renders long documents in chunks and large tables in batches. Headings populate the contents panel. Copy Markdown strips internal page markers.

**Compare and edit.** Compare asks for `/api/view?original=…` and aligns the two panes using page markers when available. Edit puts the draft beside the original or a deferred live preview. The reader installs a navigation guard and sends ordered unsaved-state updates to Python so the window can ask before closing. Only the flag is sent during these updates. The draft stays in React until Save.

**Other files.** `Service._view()` chooses one of three response shapes.

| Response | How the service gets it | How the UI uses it |
| --- | --- | --- |
| `pages` | Opens a PDF or supported picture, or obtains a Word or PowerPoint PDF preview through Office. | Fetches page PNGs by key, then adds selectable text and hit rectangles where available. |
| `markdown` | Runs the preview engine for a supported document when page preview is unavailable. | Renders temporary text and pictures using a `/preview/` base. No Mark is created. |
| `none` | The source is unsupported, locked, unreadable, or an original lacks a page preview. | Shows a message and offers to open the file externally. |

The **original** branch stops before the temporary Markdown fallback. For example, an XLSX opened directly can display a temporary table view, while the stored Excel original beside a Mark must be opened in its own application. The server keeps up to 12 converted Markdown previews and 40 rendered page images in memory. A shared lock serializes page access to PyMuPDF within the server process.

### Three searches, three sources of text

| User action | Code path | What it can find |
| --- | --- | --- |
| Ctrl+K across the Library | `Palette.tsx → /api/search → Library.search → Index.text` | All query words must appear across the document name and searchable text. Names and phrase matches rank highly. Up to 50 document hits are returned. React adds matching folder names separately. |
| Ctrl+F in Markdown | `FindBar.tsx → find.ts → findRanges` | Matches in rendered text, including phrases split across formatted spans. Large tables can reveal more rows when moving to the next match. |
| Ctrl+F in a page preview | `FindBar.tsx → /api/page-find → Service._page_find` | Existing PDF text and its coordinates. `PageText.tsx` separately loads selectable text near the viewport from `/api/page-text`. |

The search index wakes on a state request or when search sees uncached documents. Markdown is searched directly through `Library._words()`. For other documents, `Index` calls its own engine with the internal target `text` and caches up to four million characters per document. Cache names depend on path, modification time and size. A later scan removes obsolete entries. A read that fails or exceeds 180 seconds is skipped for that cache key during the session.

The palette retries after 1.5 seconds while the API reports unread files. A content hit can carry the query into the reader and allow individual-word matching when the phrase is absent. **A scanned PDF can be visible but have no searchable text.** Indexing and in-page find skip OCR. Converting the scan to Markdown creates searchable text if OCR succeeds.

### Export from the reader

The reader renders the entire saved Mark again with `full` enabled, so collapsed table rows are included. It removes missing-image placeholders and posts HTML to `/api/export`. Python asks for a destination, embeds available Library pictures as data URLs, adds print styling, and writes HTML or asks headless Edge to print a PDF. Cancelling the dialog yields no saved path. This route does not enqueue work or register a new Library result.

**Source trail** · `ui/src/Reader.tsx:113-169` · `ui/src/Markdown.tsx:10-121` · `ui/src/Viewer.tsx:21-114` · `ui/src/FindBar.tsx:7-72` · `ui/src/Palette.tsx:21-56` · `marks/server.py:653-785` · `marks/index.py:15-160` · `marks/library.py:268-300` · `marks/export.py:26-81`

## Image tools

Both tools accept an upload or a `{root, path}` reference. Their requests use separate engines and return results directly to the tool screen. Neither creates a conversion tray entry.

### Image to text

1. `Home` calls `useScanned()`. `POST /api/scan` stages a temporary image, and the scan engine reads the first frame. A newer scan request can interrupt an older one.
2. Pillow corrects orientation, ZXing reads barcodes and QR codes, and the same `PageReader` used by PDF conversion reads text and word positions. The scan module maps rotated coordinates back to the displayed image, filters text inside codes and orders lines into blocks.
3. The response contains a key, dimensions, lines, word ranges, polygons, codes and a flag for additional frames. React loads the image from `/scan/<key>` and overlays selectable regions. Detected codes start selected.
4. The user can edit separate fields or a joined field and copy text. The field layout preference persists. Highlights stay in UI memory. The server unlinks the temporary input after processing and retains up to three display images in memory.

### Compress

1. `POST /api/compress` creates a temporary working copy and returns a key, size and any PDF page dimensions. The service keeps at most two working entries.
2. `POST /api/compress/run` requests `small`, `balanced` or `best`. Previously calculated levels can be reused. A newer choice can cancel ongoing work. `/compress/<key>/<which>` serves the original or the chosen result for comparison.
3. Pillow handles still images. BMP produces a PNG copy. For PDFs the worker rejects locked, signed or empty documents, recompresses images and tries font subsetting. It compares extracted page text, link URI lists and the table of contents, retrying without font subsetting if necessary.
4. A result must be at most 97% of the original byte size to be offered for saving. `POST /api/compress/save` copies an eligible result to the Library or a native save destination. `/api/compress/close` releases the working directory.

**Source trail** · `ui/src/Scan.tsx:33-46` · `ui/src/Scan.tsx:82-200` · `marks/scan.py:11-126` · `ui/src/Compress.tsx:41-95` · `marks/compress.py:8-111` · `marks/server.py:313-374` · `marks/server.py:593-651`

## Interface map

All paths in this table are relative to `ui/src/`. The program uses React state and `ActionsContext` for screen changes. A view change usually updates the visible component without reloading the web page.

| Files | Responsibilities and connections |
| --- | --- |
| `main.tsx`, `App.tsx` | Mount the app and own the state snapshot, selected view, dialogs, file inputs, draft PDF and polling. Refresh on window focus picks up external changes. |
| `actions.tsx`, `api.ts` | Define shared actions, navigation and dialog types, HTTP helpers, upload forms, session data shapes and file utilities. |
| `Home.tsx`, `Sidebar.tsx`, `MarkList.tsx` | Choose the target or tool, build the navigation tree and display recent, favorite or folder contents from the state snapshot. |
| `Outside.tsx`, `Dialogs.tsx` | Browse a registered external root or request changes to Library files, folders, settings and versions. Dialogs also display build-time licenses. |
| `Stage.tsx`, `Tray.tsx` | Manage PDF drafts before submission and display queue status after submission. The app remembers submitted drafts by conversion ID so some failed jobs can be edited. |
| `Reader.tsx`, `Markdown.tsx` | Read, edit, compare, render, copy and export Markdown. |
| `Viewer.tsx`, `PageText.tsx` | Display ordinary files and stored originals, expose valid target actions and overlay selectable text on page images. |
| `Palette.tsx`, `FindBar.tsx`, `find.ts` | Search the Library, carry a query into the selected document, and navigate local text or PDF hits. |
| `Scan.tsx`, `Compress.tsx` | Manage image selections, field corrections, compression levels, before/after views and explicit saves. |
| `Titlebar.tsx` | Connect the custom title bar to `/api/window`. Python's `Frame` posts window changes onto the Windows Forms UI thread. |
| `Mascot.tsx`, `Waiting.tsx`, `SlideText.tsx`, `Toasts.tsx` | Supply icons and branding, loading states and page placeholders, overflow text behavior and transient messages. |

The `components/ui/` folder contains 18 reusable controls. Fourteen are referenced by the application, including the tree, dialogs, menus, split panels, buttons, fields and loading indicators. The empty state, progress tracker, separator and switch modules have no direct import in this snapshot. `main.tsx` loads `styles/app.css`, which defines the layout, theme variables and local Plus Jakarta Sans fonts. The separate `styles/affectui-theme.css` has no import in the application code.

## Route reference

Each number is the route declaration line in `marks/server.py`. The parameterized conversion route handles four actions. It counts as one of **36 API routes**. Seven additional GET routes serve the interface and binary content.

### Read application data

| Method and path | UI caller | Service behavior | Line |
| --- | --- | --- | ---: |
| `GET /api/state` | App | List Library contents, views, settings, targets and queue. Wake the index. | 214 |
| `GET /api/conversions` | App, Tray | Read conversion summaries and progress. | 231 |
| `GET /api/licenses` | Dialogs | Get the collected licenses or a specific part. | 235 |
| `GET /api/mark` | Reader | Read a Mark by id, including its text, version and backup list. | 245 |
| `GET /api/view` | Viewer | Resolve root and path, or a Mark's original, to pages, Markdown or none. | 249 |
| `GET /api/folder` | Outside | List one directory under a viewed root. | 256 |
| `GET /api/search` | Palette | Rank Library hits for q and report unread files. | 260 |
| `GET /api/page-text` | PageText | Get normalized text rectangles for one page. | 274 |
| `GET /api/page-find` | FindBar | Find a phrase across pages, optionally falling back to words. | 279 |

### Submit work or change state

| Method and path | UI caller | Service behavior | Line |
| --- | --- | --- | ---: |
| `POST /api/scan` | Scan | Read an upload or existing picture into text and code regions. | 284 |
| `POST /api/add` | App, Stage | Stage one upload with target, folder, subfolder and linked pictures. | 306 |
| `POST /api/compress` | Compress | Prepare an upload or visible file and issue a compression key. | 313 |
| `POST /api/compress/run` | Compress | Calculate or reuse a result by key and level. | 324 |
| `POST /api/compress/save` | Compress | Save an eligible result to the Library or a chosen path. | 329 |
| `POST /api/compress/close` | Compress | Drop the working entry, stop pending work and clear its files. | 351 |
| `POST /api/combine` | Stage | Stage the ordered inputs and enqueue one combined PDF. | 376 |
| `POST /api/convert` | App, Viewer | Stage an existing document and enqueue the requested target. | 397 |
| `POST /api/conversion/<action>` | Tray, Dialogs | Dispatch stop, retry, clear or again. Return the queue list. | 405 |
| `POST /api/mark/save` | Reader | Check version and persist edited text. Return the new version. | 417 |
| `POST /api/mark/restore` | Dialogs | Restore a named backup and retain the current text. | 421 |
| `POST /api/unsaved` | Reader via api.ts | Set the flag checked by the native close handler. | 425 |
| `POST /api/mark/favorite` | App | Update Mark metadata or the ordinary-file favorites list. | 430 |
| `POST /api/mark/move` | Dialogs | Move or rename a document. Return its new ID. | 439 |
| `POST /api/mark/delete` | Dialogs | Send a document and applicable assets to the Recycle Bin. | 446 |
| `POST /api/mark/opened` | Reader, Viewer | Record a Library document as recently opened. | 450 |
| `POST /api/folder/create` | Dialogs | Create a folder under a chosen parent. | 454 |
| `POST /api/folder/rename` | Dialogs | Rename a folder and update references by path prefix. | 458 |
| `POST /api/folder/move` | Dialogs | Move a folder and update references by path prefix. | 463 |
| `POST /api/folder/delete` | Dialogs | Send a Library subfolder to the Recycle Bin. | 472 |
| `POST /api/view/open` | App | Choose and register an external folder for browsing. | 478 |
| `POST /api/view/close` | Outside | Remove a viewed root from the settings list. | 488 |
| `POST /api/settings` | App, Dialogs | Persist allowed preferences and apply a window style change. | 492 |
| `POST /api/window` | App, Titlebar | Set color, minimize, toggle maximize, close or query window state. | 503 |
| `POST /api/library/choose` | App, Dialogs | Choose the current Library and swap its recent and favorite lists. | 514 |
| `POST /api/open` | Multiple screens | Ask Windows to open a file, original, folder or supported link. | 533 |
| `POST /api/export` | Reader | Pick an output path and export the supplied rendering as HTML or PDF. | 552 |

### Serve pages and binary data

| Method and path | UI caller | Service behavior | Line |
| --- | --- | --- | ---: |
| `GET /` | Desktop host | Load the built index and establish the session cookie. | 157 |
| `GET /assets/<name:path>` | Browser | Read built scripts, styles and fonts. | 166 |
| `GET /files/<name:path>` | Markdown | Read a permitted picture from a Library companion folder. | 170 |
| `GET /preview/<key>/<folder>/<name>` | Markdown | Read a picture from a temporary preview. | 180 |
| `GET /scan/<key>` | Scan | Fetch the display image for a scan key. | 189 |
| `GET /page` | Viewer | Render page n at width w for the supplied key. | 198 |
| `GET /compress/<key>/<which>` | Compress | Show the original or a selected level, optionally by PDF page. | 360 |

## Build and tests

### How the source becomes a Windows application

1. `build.ps1` reads the version from `marks/__init__.py`. `ui/package.json` invokes TypeScript and Vite. `ui/vite.config.ts` puts the built interface in `marks/ui/`, the directory that `server.py` serves. The ZIP includes the UI source. The generated directory is excluded by `.gitignore`.
2. `ui/icon.mjs` renders the React mascot as SVG. `packaging/make_icon.py` uses headless Edge and Pillow to produce the Windows icon and packaging image.
3. `packaging/marks.spec` tells PyInstaller to bundle the launcher, Python code, built UI, document libraries, OCR resources and licenses into a Windows application directory. `packaging/licenses.py` collects dependency notices into `marks/licenses.json` for Settings. It can halt the build if license information is missing.
4. `packaging/marks.iss` builds the per-user installer, installs under the local Programs directory and creates shortcuts. Installed files and user documents have separate locations.

The Python dependencies are listed in `requirements.txt` and `requirements-dev.txt`. The UI dependencies and their locked versions are in `ui/package.json` and `ui/package-lock.json`. The TypeScript configs cover the application and build tooling separately. `docs/adr/` explains the choices of pywebview, ordinary Library files and Microsoft Office rendering. `GLOSSARY.md` defines the project's terminology.

### Tests as examples of expected behavior

The seven test modules contain **95 test functions** before parameter expansion. `tests/make_samples.py` generates example files for them. These counts describe the source. No test suite was run for this walkthrough.

| Module | Functions | Useful examples to read |
| --- | ---: | --- |
| `tests/test_app.py` | 30 | The fixture at line 111 starts a temporary service with a fake native window. Start at line 154 for upload through export, 362 for backed-up pictures, 390 for a moved folder during queued work, or 446 for search. |
| `tests/test_converter.py` | 31 | Document readers, layout, encoding, picture extraction and rejected inputs. Lines 223–274 cover OCR selection, long screenshots and scans without text. |
| `tests/test_targets.py` | 12 | Numeric interpretation, worksheet output, Office and fallback printing, refusal cases, PDF ordering and bookmarks. |
| `tests/test_word.py` | 6 | Generated Word content, merged cells, page orientation, pictures and optional opening in Word. |
| `tests/test_links.py` | 7 | Office references, field results, legacy document handling and optional Word behavior. |
| `tests/test_scan.py` | 4 | Word coordinates, reading order, rotation, camera orientation and invalid images. |
| `tests/test_compress.py` | 5 | Transparency, minimum savings, PDF content checks and refused inputs. |

For a short reading path through the code, start with `tests/test_app.py:154-181`. Follow the upload into `marks/server.py:306-311`, then `marks/conversions.py:169-196` and `marks/engine.py:17-49`. From there, follow the format reader in `marks/converter.py` or the output writer in `marks/targets.py`. Return to `marks/library.py:304-346` to see how a Mark reaches disk and `ui/src/App.tsx:93-111` to see how the interface learns it is ready.

## Scope

This guide describes the source snapshot for **Marks 1.7.5**. The local ZIP matched the attachment's filename and size of 786,913 bytes. Its archive integrity check passed, and all 111 files matched the adjacent extracted project byte for byte. The attachment itself could not be downloaded for a separate byte comparison.

The inventory includes 17 Python modules in `marks/`, 25 application TypeScript and TSX files directly under `ui/src/`, 18 reusable UI controls, eight Python files under `tests/`, and the build, configuration, documentation, license and asset files. The route table was checked against the server declarations and frontend request paths. Source references use paths relative to the project root and one-based line numbers.

This was a static review. The application, build scripts, Office integrations, OCR models and tests were not executed. The descriptions follow the code and test expectations. Runtime behavior on a particular Windows installation remains unverified. The project files were left unchanged.
