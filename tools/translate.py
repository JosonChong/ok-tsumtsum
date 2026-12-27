"""Makes the files that ok-script reads the translations from. Run it after changing i18n/texts.json, which has
every text of the app: English, and its Traditional Chinese, Simplified Chinese and Japanese."""
import json
import struct
from pathlib import Path

FOLDER = Path(__file__).resolve().parents[1] / 'i18n'
LANGUAGES = ('zh_TW', 'zh_CN', 'ja')


def compile_mo(texts):
    """The binary format of gettext: sorted texts, then where each one starts."""
    texts = {'': 'Content-Type: text/plain; charset=UTF-8\n', **texts}
    keys = sorted(texts, key=str.encode)
    data, places = b'', []
    start = 28 + 16 * len(keys)
    for block in (keys, [texts[key] for key in keys]):
        for text in block:
            places += [len(text.encode()), start + len(data)]
            data += text.encode() + b'\0'
    return struct.pack('<7I', 0x950412de, 0, len(keys), 28, 28 + 8 * len(keys), 0, 0) + \
        struct.pack(f'<{len(places)}I', *places) + data


def files():
    texts = json.loads((FOLDER / 'texts.json').read_text('utf-8'))
    result = {'en': compile_mo({})}  # English is the text itself
    for i, language in enumerate(LANGUAGES):
        result[language] = compile_mo({english: other[i] for english, other in texts.items()})
    return {FOLDER / language / 'LC_MESSAGES' / 'ok.mo': data for language, data in result.items()}


if __name__ == '__main__':
    for file, data in files().items():
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(data)
        print(file)
