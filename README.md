# Recovery Booklet Generator

A lightweight, local Python utility for turning account recovery codes into a clean, printable A5 booklet.

Recovery codes are often distributed as individual text files with inconsistent formatting. This tool collects them into a single, consistently formatted PDF designed for offline storage in a safe or document box. Each service or account receives its own A5 card, with readable monospaced codes and checkboxes to mark used codes.

## Preview

![Example A4 output with two A5 recovery-code cards](examples/booklet-preview.png)

*Example output using fictional recovery codes.*

## Features

- Recursive import of `.txt` files with arbitrary filenames and nested account folders.
- Automatic detection of common recovery-code formats.
- Side-by-side review of original files and editable extracted codes.
- A4 landscape PDFs with two A5 cards per page.
- Optional booklet imposition for double-sided printing, nesting and folding.
- Embedded monospaced fonts, automatic font sizing, fold markers and page numbers.
- Graphical interface and command-line support.
- Fully local processing, with no network access required or intermediate plaintext files created by the script.

## Installation

Requirements: Python 3, ReportLab and Tkinter (for the graphical interface). Tkinter is included with most standard Windows Python installations; on Linux it may need to be installed separately through your distribution's package manager.

Download or clone this repository, open a terminal in its directory and install ReportLab:

```bash
python -m pip install reportlab
```

## Usage

### Import a recovery folder (recommended)

Organize your original recovery files by service and, optionally, by account or subservice. Filenames do not need to follow a particular convention.

```text
Recovery Codes/
├── Google/
│   ├── Personal/
│   │   └── backup-codes.txt
│   └── Work/
│       └── google-codes.txt
├── GitHub/
│   └── github-recovery-codes.txt
└── Bitwarden/
    └── recovery.txt
```

Launch the application:

```bash
python recovery_booklet_generator.py
```

1. Click **Choose recovery folder...** and select the parent directory containing your service folders.
2. Compare the extracted codes on the left with the original file on the right. Unrecognized lines are highlighted; add missing codes or remove incorrectly detected text. Use **Copy selected text** to copy from the original file.
3. Click **Mark this file reviewed / next** for each file.
4. Optionally enable **Booklet imposition** or choose a custom `.ttf` font.
5. Click **Generate PDF...** and choose a new output filename.

The original files are never modified. Review status and manual corrections are not saved between sessions. Folder import scans every `.txt` file, so select only a directory containing recovery-code exports.

### Manual input

Alternatively, paste codes directly into the left panel or create a combined UTF-8 text file with a heading for each service and one code per line. Use `Service / Account` for an optional subtitle.

```text
[Google / Personal]
0000 0001
0000 0002

[GitHub]
DEMO-0001
DEMO-0002
```

All codes above are fictional examples.

### Command line

Generate a PDF from a combined text file:

```bash
python recovery_booklet_generator.py codes.txt -o recovery.pdf
```

Open a recovery folder in the graphical review interface:

```bash
python recovery_booklet_generator.py "Recovery Codes" --booklet
```

Generate a booklet from a folder without graphical review (only after independently verifying the extraction):

```bash
python recovery_booklet_generator.py "Recovery Codes" -o recovery.pdf --booklet --accept-detected
```

Use `--font path/to/font.ttf` to override the default code font, or `--help` to see all available options. Existing output files are not overwritten.

## Printing

| Setting | Standard layout | Booklet imposition |
| --- | --- | --- |
| Paper | A4 | A4 |
| Orientation | Landscape | Landscape |
| Scaling | Actual size / 100% | Actual size / 100% |
| Printing | Single-sided | Double-sided, flip on short edge |
| Pages per sheet (printer setting) | 1 | 1 |
| Assembly | Fold sheets individually | Nest sheets and fold together |

Booklet mode rearranges pages automatically and adds blank slots where necessary. Do not enable the printer's own booklet mode. Print a test using fictional codes first to confirm the duplex orientation.

## Fonts

The generator automatically selects Consolas on Windows or one of its supported system fonts on Linux and macOS (DejaVu Sans Mono, Noto Sans Mono or Andale Mono, depending on availability). A custom monospaced TrueType font such as OCR-B or JetBrains Mono can also be supplied. The selected code font is embedded in the PDF.

## Security and limitations

Recovery codes are sensitive authentication credentials. This tool formats them; it does not encrypt, generate or validate them against service providers.

- The parser is heuristic and may miss valid codes or misidentify other text. Always compare the final codes with the original exports, including their count and exact spelling.
- The generated PDF is **unencrypted**. Store input files and PDFs in an encrypted workspace (e.g. VeraCrypt) and keep printed copies in a secure physical location.
- Run the tool on a trusted device. Clipboard history, application caches and printer spool files may retain sensitive information outside the workspace.
- Never commit actual recovery codes, generated recovery PDFs or personal account information to a Git repository. Use fictional data for examples, screenshots and bug reports.

