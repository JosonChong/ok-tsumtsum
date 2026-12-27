"""Shows which Tsum the app plays with, and the script of each Tsum."""
from pathlib import Path

from ok import Icon
from ok.gui.widget.CustomTab import CustomTab
from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QFont, QGuiApplication, QIcon
from PySide6.QtWidgets import (QComboBox, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPlainTextEdit,
                               QPushButton, QSpinBox, QVBoxLayout, QWidget)

from src.game import coins, settings
from src.game.host import ROOT
from src.game.tsums import tsums
from src.tasks.GameTask import STORAGE

COPY, COPIED = 'Copy', 'Copied ✓'
SHARED = 'Linking (all Tsums)'
ORIGINAL = 'original:'  # before a Skill Type, in the list
REPLACED = {'block_lukej_s': 'luke', 'block_cpt_ly_s': 'lightyear'}


class TsumTab(CustomTab):
    icon = Icon.PEOPLE

    def __init__(self, folder=STORAGE / 'tsums'):
        super().__init__()
        self.folder = Path(folder)
        self.memory = None
        self.skill = next(s for s in settings.load()[1] if s.key == 'skillType')
        self.now, self.note, self.coins = QLabel(), QLabel(), QLabel()
        self.note.setWordWrap(True)
        self.coins.setWordWrap(True)
        self.list = QListWidget()
        self.list.setIconSize(QSize(44, 44))
        self.list.setFixedWidth(350)
        self.choice = QComboBox()
        for title in self.skill.options:
            self.choice.addItem(self.tr(title), title)
        self.level = QSpinBox(minimum=1, maximum=6, prefix=self.tr('Skill Level') + ': ')
        self.level.valueChanged.connect(self.save_level)
        self.code = QPlainTextEdit(readOnly=True)
        self.code.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.code.setFont(QFont('Consolas', 10))
        self.code.setMinimumHeight(480)
        right = QVBoxLayout()
        for widget in (self.coins, self.note, self.choice, self.level, self.code):
            right.addWidget(widget)
        content = QWidget()
        row = QHBoxLayout(content)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.list)
        row.addLayout(right, 1)
        self.add_widget(self.now)
        self.add_card(self.tr('Tsum scripts'), content)
        self.add_card(self.tr('Add a Tsum with your AI agent'), self.agent_card())
        self.list.currentItemChanged.connect(self.show_script)
        self.choice.activated.connect(self.save_skill)
        self.reload()

    @property
    def name(self):
        return 'Tsums'

    def agent_card(self):
        hint = QLabel(self.tr('Type the name of the Tsum, copy the text and give it to your AI agent (Claude Code, Codex, '
                              '...), opened in the folder of this app.'))
        hint.setWordWrap(True)
        self.wanted = QLineEdit(placeholderText=self.tr('Name of the Tsum, e.g. Doctor Doom'))
        self.copy = QPushButton(self.tr(COPY))
        self.prompt = QPlainTextEdit(readOnly=True)
        self.prompt.setMinimumHeight(300)
        self.wanted.textChanged.connect(self.show_prompt)
        self.copy.clicked.connect(self.copy_prompt)
        card = QWidget()
        column, row = QVBoxLayout(card), QHBoxLayout()
        column.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.wanted, 1)
        row.addWidget(self.copy)
        column.addWidget(hint)
        column.addLayout(row)
        column.addWidget(self.prompt)
        return card

    def show_prompt(self):
        """What to tell the agent. A Tsum the app has already seen comes with its picture and Skill Type."""
        item = self.list.currentItem()
        learned = item.data(Qt.UserRole) if item else ''
        picture, skill = 'Ask me to open that page if you need it.', 'unknown'
        if learned in self.memory.learned:
            picture = f'The app has already saved it: copy {self.folder / learned}.png.'
            skill = self.skill.to_ui(self.memory.skill_type(learned))
        text = (tsums.FOLDER / 'prompt.md').read_text('utf-8').strip()
        for key, value in {'name': self.wanted.text().strip() or '[name of the Tsum]', 'project': ROOT,
                           'skill': skill, 'picture': picture}.items():
            text = text.replace('{%s}' % key, str(value))
        self.prompt.setPlainText(text)
        self.copy.setText(self.tr(COPY))

    def copy_prompt(self):
        QGuiApplication.clipboard().setText(self.prompt.toPlainText())
        self.copy.setText(self.tr(COPIED))

    def showEvent(self, event):
        super().showEvent(event)
        self.reload()

    def reload(self):
        self.memory = tsums.Tsums(self.folder)
        last = self.memory.last
        self.earned = coins.results(self.folder.parent / 'rounds.jsonl')
        self.now.setText(self.tr('Playing with: {name}').format(name=self.title(last)) if last else
                         self.tr('The app recognizes your Tsum on the home page when it starts a round.'))
        self.list.clear()
        best = sorted([*tsums.NAMES, *self.memory.learned],
                      key=lambda n: -self.earned[n]['minute'] if n in self.earned else float('inf'))
        for name in best:
            folder = tsums.FOLDER if name in tsums.NAMES else self.folder
            item = QListWidgetItem(QIcon(str(folder / f'{name}.png')), self.title(name) + (' ★' if name == last else '')
                                   + self.per_minute(name))
            item.setData(Qt.UserRole, name)
            self.list.addItem(item)
        shared = QListWidgetItem(self.tr(SHARED))
        shared.setData(Qt.UserRole, '')
        self.list.addItem(shared)
        heading = QListWidgetItem(self.tr('Original script'))
        heading.setFlags(Qt.NoItemFlags)
        self.list.addItem(heading)
        for title in self.skill.options:
            item = QListWidgetItem(self.tr(title))
            item.setData(Qt.UserRole, ORIGINAL + self.skill.to_script(title))
            self.list.addItem(item)
        names = [self.list.item(i).data(Qt.UserRole) for i in range(self.list.count())]
        self.list.setCurrentRow(names.index(last) if last in names else 0)

    def per_minute(self, name):
        if name not in self.earned:
            return ''
        return '\n' + self.tr('{coins} coins / min').format(coins=f"{self.earned[name]['minute']:,}")

    def show_earned(self, name):
        earned = self.earned.get(name)
        self.coins.setVisible(bool(earned))
        if earned:
            self.coins.setText(self.tr(
                'Last {rounds} rounds, on average: {before} coins before the +Coin bonus, {after} with it, {seconds} s '
                'with menus. The items are taken off the coins per minute.').format(
                **{key: f'{value:,}' for key, value in earned.items()}))

    def title(self, name):
        if name not in tsums.NAMES:
            return f'Tsum {name[4:]}'
        return self.tr(tsums.english(name))

    def show_script(self, item, _=None):
        if item is None:
            return
        self.show_prompt()
        name = item.data(Qt.UserRole)
        self.show_earned(name)
        learned = name in self.memory.learned
        self.choice.setVisible(learned)
        self.level.setVisible(name in tsums.LEVELS)
        if name in tsums.LEVELS:
            self.level.blockSignals(True)
            self.level.setValue(self.memory.level(name))
            self.level.blockSignals(False)
        if learned:
            self.choice.setCurrentIndex(self.choice.findData(self.skill.to_ui(self.memory.skill_type(name))))
            self.note.setText(self.tr('This Tsum has no script of its own yet: it plays with the shared linking and '
                                      'this Skill Type. To get one written, see below.'))
            self.code.setPlainText('')
            return
        if name.startswith(ORIGINAL):
            self.show_original(name[len(ORIGINAL):])
            return
        file = tsums.FOLDER / f'{name}.js' if name else tsums.FOLDER.parent / 'play.js'
        special = self.tr('Only what is special about this Tsum. The rest is in "{shared}".').format(shared=self.tr(SHARED))
        shown = file.relative_to(ROOT)
        self.note.setText(f'{shown}\n{special}' if name else str(shown))
        self.code.setPlainText(file.read_text('utf-8'))

    def show_original(self, skill_type):
        note = self.tr('How the original script uses this skill. Your Tsum plays like this with the Skill Type '
                       '"{title}".').format(title=self.tr(self.skill.to_ui(skill_type)))
        if skill_type.startswith('block_') and skill_type != 'block_pair_tsum':
            note += '\n' + self.tr('The app has no picture of this Tsum. Play one round with it: it then appears at the '
                                   'top of this list, and you choose this Skill Type for it there, once.')
        if skill_type in REPLACED:
            note = self.tr('How the original script uses this skill. With Better Playing, {name} has a better one '
                           'above.').format(name=self.title(REPLACED[skill_type]))
        self.note.setText(note)
        self.code.setPlainText(tsums.original(skill_type) or '// ' + (
            self.tr('For two Tsums in one: taps each of the two skill buttons when it is full.')
            if skill_type == 'block_pair_tsum' else self.tr('Taps the skill button when it is full.')))

    def save_level(self, level):
        self.memory = tsums.Tsums(self.folder)
        self.memory.set_level(self.list.currentItem().data(Qt.UserRole), level)

    def save_skill(self):
        name = self.list.currentItem().data(Qt.UserRole)
        if name in self.memory.learned:
            # The task may have remembered another Tsum meanwhile.
            self.memory = tsums.Tsums(self.folder)
            self.memory.set_skill_type(name, self.skill.to_script(self.choice.currentData()))
            self.show_prompt()
