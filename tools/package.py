"""Builds the ready-to-run download: dist/ok-tsumtsum.zip, with Python and everything it needs inside.

GitHub does this for every version tag, see .github/workflows/release.yml. By hand: python tools/package.py
"""
import os
import shutil
import sys
import sysconfig
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / 'dist' / 'ok-tsumtsum'
OWN = 'main.py', 'src', 'script', 'i18n', 'icons', 'README.md', 'docs', 'LICENSE'
SKIP = shutil.ignore_patterns('__pycache__', '*.pyc', 'site-packages', 'test', 'tests', 'idlelib', 'tkinter', 'ensurepip',
                              'turtledemo', 'Doc', 'tcl', 'libs', 'include', 'Scripts', 'share')
SKIP_PACKAGES = shutil.ignore_patterns('__pycache__', '*.pyc', 'pip', 'pip-*', 'pytest', '_pytest', 'pytest-*')
START = '@echo off\r\ncd /d "%~dp0"\r\nstart "" python\\pythonw.exe main.py\r\n'


def build():
    shutil.rmtree(FOLDER, ignore_errors=True)
    python = FOLDER / 'python'
    shutil.copytree(sys.base_prefix, python, ignore=SKIP)
    shutil.copytree(sysconfig.get_path('purelib'), python / 'Lib' / 'site-packages', ignore=SKIP_PACKAGES)
    for name in OWN:
        source = ROOT / name
        if source.is_dir():
            shutil.copytree(source, FOLDER / name, ignore=shutil.ignore_patterns('__pycache__'))
        else:
            shutil.copy2(source, FOLDER / name)
    if version := os.environ.get('GITHUB_REF_NAME'):  # the tag
        config = FOLDER / 'src' / 'config.py'
        config.write_text(config.read_text('utf-8').replace('version = "dev"', f'version = "{version}"'), 'utf-8')
    (FOLDER / 'Start ok-tsumtsum.bat').write_text(START, newline='')
    return Path(shutil.make_archive(str(FOLDER), 'zip', FOLDER.parent, FOLDER.name))


if __name__ == '__main__':
    file = build()
    print(file, f'{file.stat().st_size / 1e6:.0f} MB')
