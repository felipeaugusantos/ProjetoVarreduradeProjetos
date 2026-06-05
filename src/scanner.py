"""
Directory scanner: locates versioned project folders and reads .exe metadata.
"""
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from .version_reader import read_from_file, read_from_zip, normalize_version

ESSENTIAL_EXES = ["Autcom.exe", "AutcomTinta.exe", "libAutban.exe", "libAuttin.exe"]
AUTCOM_EXE = "Autcom.exe"
CMDS_SUBDIR = "comandosCMD"
LOCAL_BAT = "_FechamentoArquivosLocal.bat"
CLOUD_BAT = "_FechamentoArquivosCloud.bat"
MB = 1024 * 1024
LOCAL_MAX_MB = 100
CLOUD_MIN_MB = 200


# ---------------------------------------------------------------------------
# Version extraction from folder name
# ---------------------------------------------------------------------------

def _fmt(part: str) -> str:
    try:
        return f"{int(part):02d}"
    except ValueError:
        return part


def expected_versions(folder_name: str) -> Tuple[Optional[str], Optional[str]]:
    """Derive expected FileVersion and ProductVersion from folder name.

    Folder: 379.48.2.30.74.150.90
    Parts:  [0]  [1][2][3] [4][5] [6]
    FileVersion    = parts[1:5] → 48.02.30.74
    ProductVersion = parts[2:6] → 02.30.74.150
    """
    parts = folder_name.split(".")
    if len(parts) < 6:
        return None, None
    try:
        fv = ".".join(_fmt(p) for p in parts[1:5])
        pv = ".".join(_fmt(p) for p in parts[2:6])
        return fv, pv
    except (IndexError, ValueError):
        return None, None


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------

@dataclass
class ExeInfo:
    found: bool = False
    in_zip: bool = False
    file_version: Optional[str] = None
    product_version: Optional[str] = None
    size_bytes: int = 0


@dataclass
class ProjectInfo:
    folder_name: str
    folder_path: Path
    is_zipped: bool
    expected_fv: Optional[str]
    expected_pv: Optional[str]
    exe_info: Dict[str, ExeInfo] = field(default_factory=dict)
    has_local_bat: bool = False
    has_cloud_bat: bool = False


# ---------------------------------------------------------------------------
# Scanning logic
# ---------------------------------------------------------------------------

def _find_exe(folder: Path, exe_name: str) -> ExeInfo:
    # Direct .exe in the folder
    direct = folder / exe_name
    if direct.exists():
        fv, pv, size = read_from_file(direct)
        return ExeInfo(found=True, in_zip=False, file_version=fv, product_version=pv, size_bytes=size)

    # Inside any .zip in the folder (skip comandosCMD)
    for zp in sorted(folder.glob("*.zip")):
        fv, pv, size = read_from_zip(zp, exe_name)
        if size > 0:
            return ExeInfo(found=True, in_zip=True, file_version=fv, product_version=pv, size_bytes=size)

    return ExeInfo()


def _is_version_folder(name: str) -> bool:
    parts = name.split(".")
    return len(parts) >= 6 and all(p.isdigit() for p in parts)


def scan(base_dir: str) -> List[ProjectInfo]:
    """Scan base_dir and return one ProjectInfo per versioned sub-folder."""
    base = Path(base_dir)
    if not base.is_dir():
        return []

    results: List[ProjectInfo] = []

    for entry in sorted(base.iterdir()):
        if not entry.is_dir():
            continue
        if entry.name.lower() == CMDS_SUBDIR.lower():
            continue
        if not _is_version_folder(entry.name):
            continue

        fv_exp, pv_exp = expected_versions(entry.name)

        exe_info = {exe: _find_exe(entry, exe) for exe in ESSENTIAL_EXES}

        # Project is considered "zipado" when any essential exe is inside a zip
        is_zipped = any(info.in_zip for info in exe_info.values() if info.found)
        if not is_zipped:
            is_zipped = any(True for _ in entry.glob("*.zip"))

        cmds = entry / CMDS_SUBDIR
        results.append(ProjectInfo(
            folder_name=entry.name,
            folder_path=entry,
            is_zipped=is_zipped,
            expected_fv=fv_exp,
            expected_pv=pv_exp,
            exe_info=exe_info,
            has_local_bat=(cmds / LOCAL_BAT).exists(),
            has_cloud_bat=(cmds / CLOUD_BAT).exists(),
        ))

    return results


# ---------------------------------------------------------------------------
# Actions
# ---------------------------------------------------------------------------

def run_fechamento(project: ProjectInfo, bat_type: str) -> Tuple[bool, str]:
    """Execute the fechamento bat for the given project.

    bat_type: 'local' | 'cloud'
    """
    cmds = project.folder_path / CMDS_SUBDIR
    bat = cmds / (LOCAL_BAT if bat_type == "local" else CLOUD_BAT)
    if not bat.exists():
        return False, f"Arquivo não encontrado: {bat}"
    try:
        subprocess.Popen(
            ["cmd", "/c", str(bat)],
            cwd=str(project.folder_path),
            creationflags=subprocess.CREATE_NEW_CONSOLE if hasattr(subprocess, "CREATE_NEW_CONSOLE") else 0,
        )
        return True, f"Iniciado: {bat.name}"
    except Exception as exc:
        return False, str(exc)


def copy_zips(project: ProjectInfo, dest_dir: str, copy_type: str) -> Tuple[bool, str]:
    """Copy .zip files from project folder to dest_dir after validating autcom.exe size.

    copy_type: 'local' (autcom < 100 MB) | 'cloud' (autcom > 200 MB)
    """
    autcom = project.exe_info.get(AUTCOM_EXE)
    if not autcom or not autcom.found:
        return False, "Autcom.exe não encontrado no projeto."

    size_mb = autcom.size_bytes / MB
    if copy_type == "local" and size_mb >= LOCAL_MAX_MB:
        return False, (
            f"Autcom.exe ({size_mb:.1f} MB) deve ser menor que {LOCAL_MAX_MB} MB "
            f"para cópia local."
        )
    if copy_type == "cloud" and size_mb <= CLOUD_MIN_MB:
        return False, (
            f"Autcom.exe ({size_mb:.1f} MB) deve ser maior que {CLOUD_MIN_MB} MB "
            f"para cópia cloud."
        )

    dest = Path(dest_dir)
    try:
        dest.mkdir(parents=True, exist_ok=True)
    except Exception as exc:
        return False, f"Não foi possível criar destino: {exc}"

    zips = list(project.folder_path.glob("*.zip"))
    if not zips:
        return False, "Nenhum arquivo .zip encontrado na pasta do projeto."

    copied, errors = 0, []
    for zp in zips:
        try:
            shutil.copy2(str(zp), str(dest / zp.name))
            copied += 1
        except Exception as exc:
            errors.append(f"{zp.name}: {exc}")

    if copied == 0:
        return False, "Nenhum arquivo copiado.\n" + "\n".join(errors)

    msg = f"{copied} arquivo(s) copiado(s) para:\n{dest}"
    if errors:
        msg += f"\n\n{len(errors)} erro(s):\n" + "\n".join(errors)
    return True, msg
