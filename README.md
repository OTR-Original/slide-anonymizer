# Slide Anonymizer

USE AT YOUR OWN RISK! I DO NOT GUARANTEE ANYTHING.

Remove identifying information from whole-slide images used in digital pathology.

- Whites out label and macro images (replaced with solid white — not blacked out)
- Strips identifying metadata: scan timestamps, filenames, scanner IDs
- Preserves scanner type and all image parameters needed for viewing and analysis

**Supported formats:** Aperio SVS, Hamamatsu NDPI

**No external dependencies.** Pure Python — no Pillow, no OpenSlide, no native libraries required.

> ⚠️ **Files are modified in-place.** Always work on copies if you need to preserve originals.

---

## Downloads

Pre-built apps are available on the [Releases](https://github.com/OTR-Original/slide-anonymizer/releases) page:

- **Windows** — Download `SlideAnonymizer-Windows.zip`, unzip, and double-click `Slide Anonymizer.bat`
- **macOS** — Download `SlideAnonymizer-macOS.zip`, unzip, and open the app

---

## Usage

### Windows GUI

1. Download and unzip `SlideAnonymizer-Windows.zip`
2. Double-click **`Slide Anonymizer.bat`** to launch
3. Drag your `.svs` or `.ndpi` files onto the window, or click "choose files…"

Optional: Install `windnd` for native Explorer drag-and-drop (`pip install windnd`). The app works without it — you just use the file picker instead.

To build a standalone `.exe`: double-click `build_exe.bat` (requires Python 3.8–3.13).

### macOS App

1. Download and unzip `SlideAnonymizer-macOS.zip`
2. Open **Slide Anonymizer.app**
3. Drag your `.svs` or `.ndpi` files onto the window, or click "choose files…"

To build from source: open `macos/SlideAnonymizer.xcodeproj` in Xcode (requires macOS 14+, Xcode 15+) and select Product → Archive.

### Command Line (Python)

Works on any platform with Python 3.8+:

```bash
python anonymize-slide.py your_slide.svs
```

You can also process multiple files at once:

```bash
python anonymize-slide.py *.svs *.ndpi
```

To skip metadata stripping:

```bash
python anonymize-slide.py --no-strip-metadata your_slide.svs
```

---

## Features

- **Label & macro whiteout** — replaced with valid white JPEG or LZW image data
- **Metadata stripping** — blanks identifying fields while preserving image parameters
- **Batch rename** — optional prefix and numbering (copy to new name or rename in-place)
- **Batch processing** — drop multiple files at once

---

## What Gets Stripped

### Label & Macro Images

The label image (printed slide label — often contains patient name and accession number) and macro image (whole-slide photograph) are replaced with valid white image data. They appear as blank white rectangles in any viewer.

### SVS Metadata

These fields are blanked from the Aperio `ImageDescription` tag:

| Field | Why |
|-------|-----|
| `ScanScope ID` | Scanner serial number — identifies institution |
| `DSR ID` | Digital slide reader ID |
| `Date` | Scan date |
| `Time` | Scan time |
| `Time Zone` | Implies geographic location |
| `Filename` | Often contains patient name or accession number |

**Preserved:** `AppMag`, `MPP`, `StripeWidth`, `ScannerType`, and all image parameters.

### NDPI Metadata

| Tag | Name | Why |
|-----|------|-----|
| 306 | DateTime | Scan timestamp |
| 65442 | NDPI_Reference | Often contains original filename |

Label and macro `ImageDescription` tags are also blanked.

**Preserved:** Make (271), Model (272), Software (305) — scanner identification useful for research.

---

## How It Works

The tool modifies files in-place using direct TIFF byte manipulation. Strip data for label/macro images is overwritten with generated white image data of the exact same byte count, preserving the TIFF structure. Metadata fields are overwritten with spaces (same byte count, null-terminated).

- Full-resolution scan data is never touched
- File sizes don't change
- All TIFF pointers remain valid
- Files open normally in ImageScope, QuPath, ASAP, and other WSI viewers

---

## Credits

Based on the original [`anonymize_slide.py`](https://github.com/bgilbert/anonymize-slide) by Carnegie Mellon University, with contributions from Google, Benjamin Gilbert, and Toby C. Cornish. Extended by Christopher Woods with pure-Python white image generation, SVS/NDPI metadata stripping, batch rename, and desktop GUI apps.

## License

GNU General Public License v2. See [LICENSE](LICENSE).
