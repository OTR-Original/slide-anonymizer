# Slide Anonymizer

Remove identifying information from whole-slide images used in digital pathology.

**What it does:**
- Whites out label and macro images (replaces with solid white — not blacked out)
- Strips identifying metadata: timestamps, filenames, scanner IDs
- Preserves scanner type info (useful for research)

**Supported formats:**
- Aperio SVS
- Hamamatsu NDPI
- 3DHISTECH MRXS

**No external dependencies.** The Python version generates valid JPEG and LZW replacement data using pure Python — no Pillow, no OpenSlide, no native libraries.

## Quick Start (Command Line)

```bash
python anonymize-slide.py slide1.svs slide2.ndpi slide3.mrxs
```

That's it. Each file is modified in-place. Label and macro images are whited out, and identifying metadata is stripped.

To skip metadata stripping:
```bash
python anonymize-slide.py --no-strip-metadata slide1.svs
```

## Desktop Apps

### Windows

`windows/slide_anonymizer.py` — a tkinter GUI with drag-and-drop support.

```bash
# Run directly
python windows/slide_anonymizer.py

# Optional: install windnd for native Explorer drag-and-drop
pip install windnd
```

Features: drag-and-drop (or file picker), batch rename with configurable prefix/numbering, metadata strip toggle, processing log.

### macOS

`macos/` contains a native Swift/SwiftUI Xcode project. Open `SlideAnonymizer.xcodeproj` in Xcode and build.

Features: native drag-and-drop, batch rename, metadata strip toggle, dark UI.

Requires macOS 14+ and Xcode 15+.

## What Gets Stripped

### Label & Macro Images

The label image (printed slide label, often containing patient name and accession number) and macro image (whole-slide photograph) are replaced with solid white pixels. The replacement data is valid JPEG or LZW that any viewer can decode — the images simply appear as blank white rectangles.

### SVS Metadata

The following fields are blanked from the Aperio `ImageDescription` tag in all TIFF directories:

| Field | Why |
|-------|-----|
| `ScanScope ID` | Scanner serial number — identifies institution |
| `DSR ID` | Digital slide reader ID |
| `Date` | Scan date |
| `Time` | Scan time |
| `Time Zone` | Implies geographic location |
| `Filename` | Often contains patient name or accession number |

**Preserved:** `AppMag`, `MPP`, `StripeWidth`, `ScannerType`, and all image parameters needed for viewing and analysis.

### NDPI Metadata

| Tag | Name | Why |
|-----|------|-----|
| 306 | DateTime | Scan timestamp |
| 65442 | NDPI_Reference | Often contains original filename |

Label/macro `ImageDescription` tags are also blanked.

**Preserved:** Make (271), Model (272), Software (305) — scanner identification useful for studies.

## How It Works

The tool modifies files **in-place** using direct TIFF byte manipulation. It does not re-encode or recompress any image data. Strip data for label/macro images is overwritten with generated white image data of the exact same byte count, so the TIFF structure remains valid. Metadata fields are overwritten with spaces (same byte count, null-terminated).

This means:
- The full-resolution scan data is never touched
- File sizes don't change
- All TIFF pointers remain valid
- The files open normally in ImageScope, QuPath, ASAP, and other viewers

## Requirements

- **Python:** 3.8+
- **macOS app:** macOS 14+, Xcode 15+

No pip packages required. The Windows GUI optionally uses `windnd` for drag-and-drop, but works without it (falls back to a file picker).

## Credits

Based on the original `anonymize_slide.py` by Carnegie Mellon University, with contributions from Google, Benjamin Gilbert, and Toby C. Cornish. Extended with pure-Python white image generation, SVS/NDPI metadata stripping, batch rename, and desktop GUI apps.

## License

GNU General Public License v2. See [LICENSE](LICENSE).
