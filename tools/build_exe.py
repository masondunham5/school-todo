"""Build a standalone Windows app: dist/SchoolToDo.exe (no Python needed to run it).

pip install pyinstaller pypdf openpyxl
python tools/build_exe.py
"""

from pathlib import Path

import PyInstaller.__main__

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build"


def main() -> None:
    PyInstaller.__main__.run(
        [
            str(ROOT / "run.pyw"),
            "--name=SchoolToDo",
            "--onefile",
            "--windowed",
            "--noconfirm",
            "--clean",
            f"--icon={ROOT / 'assets' / 'icon.ico'}",
            f"--add-data={ROOT / 'school_todo' / 'assets'};school_todo/assets",
            f"--distpath={ROOT / 'dist'}",
            f"--workpath={BUILD / 'work'}",
            f"--specpath={BUILD}",
        ]
    )
    print(f"Built {ROOT / 'dist' / 'SchoolToDo.exe'}")


if __name__ == "__main__":
    main()
