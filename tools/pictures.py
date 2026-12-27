"""Draws the pictures of the README: python tools/pictures.py rounds.jsonl (the results to show, see src/game/coins.py)"""
import json
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
LANGUAGES = {'en': None, 'zh-TW': 0, 'zh-CN': 1, 'ja': 2}  # which translation in i18n/texts.json


def draw(rounds, language, tsum='lightyear'):
    from ok.gui.widget.CustomTab import CustomTab
    from PySide6.QtWidgets import QVBoxLayout, QWidget
    from src.gui.TsumTab import TsumTab
    texts, column = json.loads((ROOT / 'i18n' / 'texts.json').read_text('utf-8')), LANGUAGES[language]
    CustomTab.tr = lambda self, text: texts[text][column] if column is not None and text in texts else text
    with tempfile.TemporaryDirectory() as folder:
        shutil.copy(rounds, Path(folder) / 'rounds.jsonl')
        memory = Path(folder) / 'tsums'
        memory.mkdir()
        (memory / 'tsums.json').write_text(json.dumps({'last': tsum, 'learned': {}}))
        tab = TsumTab(memory)
        window = QWidget()  # the page itself has no background
        window.setStyleSheet('background: #101114')
        QVBoxLayout(window).addWidget(tab)
        window.resize(980, 640)
        window.show()
        picture = window.grab()
        window.close()
    file = ROOT / 'docs' / 'images' / f'tsums.{language}.png'
    file.parent.mkdir(parents=True, exist_ok=True)
    picture.save(str(file))
    return file


if __name__ == '__main__':
    from PySide6.QtWidgets import QApplication
    app = QApplication(sys.argv)
    for language in LANGUAGES:
        print(draw(sys.argv[1], language))
