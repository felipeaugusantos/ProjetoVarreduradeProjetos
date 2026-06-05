"""
Reads FileVersion and ProductVersion from PE executables,
either from disk or from inside a .zip archive.
"""
import zipfile
from pathlib import Path
from typing import Optional, Tuple

try:
    import pefile
    _PEFILE_OK = True
except ImportError:
    _PEFILE_OK = False


VersionResult = Tuple[Optional[str], Optional[str], int]


def normalize_version(v: str) -> str:
    """Normalize a version string to zero-padded dot-separated format.

    Handles both '48.2.30.74' and '48, 2, 30, 74' inputs.
    """
    if not v:
        return ""
    v = v.replace(", ", ".").replace(",", ".").strip()
    parts = v.split(".")
    try:
        return ".".join(f"{int(p):02d}" for p in parts)
    except ValueError:
        return v


def _parse_pe_bytes(data: bytes) -> Tuple[Optional[str], Optional[str]]:
    if not _PEFILE_OK or not data:
        return None, None
    try:
        pe = pefile.PE(data=data, fast_load=True)
        pe.parse_data_directories(
            directories=[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_RESOURCE"]]
        )
        file_version = None
        product_version = None

        if not hasattr(pe, "FileInfo"):
            return None, None

        for fi_group in pe.FileInfo:
            entries = fi_group if isinstance(fi_group, list) else [fi_group]
            for fi in entries:
                if not hasattr(fi, "StringTable"):
                    continue
                for table in fi.StringTable:
                    for raw_key, raw_val in table.entries.items():
                        key = (
                            raw_key.decode("utf-8", errors="replace")
                            if isinstance(raw_key, bytes)
                            else str(raw_key)
                        ).strip().lower()
                        val = (
                            raw_val.decode("utf-8", errors="replace")
                            if isinstance(raw_val, bytes)
                            else str(raw_val)
                        ).strip()
                        if key == "fileversion":
                            file_version = val
                        elif key == "productversion":
                            product_version = val

        return file_version, product_version
    except Exception:
        return None, None


def read_from_file(exe_path: Path) -> VersionResult:
    """Read version info from a PE file on disk.

    Returns (file_version, product_version, size_bytes).
    """
    try:
        data = exe_path.read_bytes()
        fv, pv = _parse_pe_bytes(data)
        return fv, pv, len(data)
    except Exception:
        return None, None, 0


def read_from_zip(zip_path: Path, exe_name: str) -> VersionResult:
    """Search for exe_name inside a zip and read its PE version info.

    Returns (file_version, product_version, size_bytes).
    """
    target = exe_name.lower()
    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            for info in zf.infolist():
                if Path(info.filename).name.lower() == target:
                    data = zf.read(info.filename)
                    fv, pv = _parse_pe_bytes(data)
                    return fv, pv, len(data)
    except Exception:
        pass
    return None, None, 0
