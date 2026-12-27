"""Reading text with Tesseract, inside this process.

Running tesseract.exe (what pytesseract does) loads the language model again for every text, about
80 ms each time. Here the library that comes with the program is loaded once and kept.
"""
import ctypes
import functools
import glob
import os

# Page segmentation modes: how the text is laid out in the image
AUTO, BLOCK, LINE, SPARSE = 3, 6, 7, 11
TSV_WORD = "5"          # the first column of a word's line in Tesseract's TSV output

# Set by reroll_bot.py from its settings
tesseract_path = r"C:\Program Files\Tesseract-OCR\tesseract.exe"


class OcrError(RuntimeError):
    """Tesseract cannot be used."""


def _library(name):
    """A DLL from Tesseract's folder; its file name ends in a version number."""
    paths = glob.glob(os.path.join(glob.escape(os.path.dirname(tesseract_path)), f"lib{name}-*.dll"))
    if not paths:
        raise OcrError(f"lib{name}-*.dll not found next to {tesseract_path}")
    try:
        return ctypes.CDLL(paths[0])
    except OSError as e:
        raise OcrError(f"Could not load {paths[0]}: {e}") from e


@functools.cache
def load():
    """(library, handle) of Tesseract. Loaded once: here, or at the first text that is read."""
    _library("leptonica").setMsgSeverity(6)      # no notes on the console about empty images
    lib = _library("tesseract")
    handle, text = ctypes.c_void_p, ctypes.c_char_p
    lib.TessBaseAPICreate.restype = handle
    lib.TessBaseAPIInit3.argtypes = [handle, text, text]
    lib.TessBaseAPISetVariable.argtypes = [handle, text, text]
    lib.TessBaseAPISetPageSegMode.argtypes = [handle, ctypes.c_int]
    lib.TessBaseAPISetImage.argtypes = [handle, text] + [ctypes.c_int] * 4
    lib.TessBaseAPIClear.argtypes = [handle]
    lib.TessBaseAPIClearAdaptiveClassifier.argtypes = [handle]
    # c_void_p and not c_char_p: the pointer itself is needed to free the text
    lib.TessBaseAPIGetUTF8Text.argtypes, lib.TessBaseAPIGetUTF8Text.restype = [handle], handle
    lib.TessBaseAPIGetTsvText.argtypes, lib.TessBaseAPIGetTsvText.restype = [handle, ctypes.c_int], handle
    lib.TessDeleteText.argtypes = [handle]
    api = lib.TessBaseAPICreate()
    data = os.path.join(os.path.dirname(tesseract_path), "tessdata")
    if lib.TessBaseAPIInit3(api, data.encode(), b"eng") != 0:
        raise OcrError(f"Tesseract could not load its English language data from {data}")
    lib.TessBaseAPISetVariable(api, b"debug_file", b"NUL")
    return lib, api


def _recognize(gray, mode, whitelist, get_text):
    """Run Tesseract on a grayscale image; get_text(lib, api) returns a pointer to the output."""
    lib, api = load()
    height, width = gray.shape
    lib.TessBaseAPISetVariable(api, b"tessedit_char_whitelist", whitelist.encode())
    lib.TessBaseAPISetPageSegMode(api, mode)
    lib.TessBaseAPISetImage(api, gray.tobytes(), width, height, 1, width)
    pointer = get_text(lib, api)
    try:
        return ctypes.string_at(pointer).decode("utf-8", "replace") if pointer else ""
    finally:
        lib.TessDeleteText(pointer)
        # Forget this image and what was learned from it, so a result never depends on earlier ones.
        lib.TessBaseAPIClear(api)
        lib.TessBaseAPIClearAdaptiveClassifier(api)


def read_text(gray, mode=AUTO, whitelist=""):
    """The text in a grayscale image. whitelist: the only characters that can occur."""
    return _recognize(gray, mode, whitelist, lambda lib, api: lib.TessBaseAPIGetUTF8Text(api))


def read_words(gray, mode):
    """[(left x, width, word)] for every word in a grayscale image."""
    tsv = _recognize(gray, mode, "", lambda lib, api: lib.TessBaseAPIGetTsvText(api, 0))
    rows = [line.split("\t", 11) for line in tsv.splitlines()]
    return [(int(row[6]), int(row[8]), row[11]) for row in rows if len(row) == 12 and row[0] == TSV_WORD]
