"""Shows the bingo cards, their missions and which Tsums fit."""
from pathlib import Path

from ok import Icon
from ok.gui.widget.CustomTab import CustomTab
from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QHBoxLayout, QHeaderView, QLabel, QListWidget,
                               QListWidgetItem, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from src.game import bingo
from src.game.bingo_words import describe
from src.tasks.BingoTask import REWARDS
from src.tasks.GameTask import STORAGE

COLUMNS = 'No.', 'Mission', 'Progress', 'Play Style', 'Tsums'
STYLES = {'normal': 'As usual', 'own_first': 'Own Tsum first', 'long_chain': 'Long chains', 'combo': 'Many combos',
          'exact': 'Stops in time', 'unknown': 'Left to you'}
MOST_TSUMS = 40  # shown at once


class BingoTab(CustomTab):
    icon = Icon.APPLICATION

    def __init__(self, folder=STORAGE / 'bingo'):
        super().__init__()
        self.folder = Path(folder)
        self.book = None
        self.note, self.about = QLabel(), QLabel()
        for label in (self.note, self.about):
            label.setWordWrap(True)
        self.reward = QComboBox()
        for title, reward in REWARDS.items():
            self.reward.addItem(self.tr(title), reward)
        self.list = QListWidget()
        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels([self.tr(title) for title in COLUMNS])
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.Fixed)
        self.table.setColumnWidth(3, 130)
        self.table.setWordWrap(True)
        self.table.verticalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.table.setMinimumHeight(420)
        self.tsums = QListWidget()
        self.tsums.setViewMode(QListWidget.IconMode)
        self.tsums.setResizeMode(QListWidget.Adjust)
        self.tsums.setMovement(QListWidget.Static)
        self.tsums.setIconSize(QSize(77, 55))
        self.tsums.setGridSize(QSize(92, 84))
        self.tsums.setMinimumHeight(190)
        left, right, content = QVBoxLayout(), QVBoxLayout(), QWidget()
        left.addWidget(self.reward)
        left.addWidget(self.list)
        for widget in (self.table, self.about, self.tsums):
            right.addWidget(widget)
        row = QHBoxLayout(content)
        row.setContentsMargins(0, 0, 0, 0)
        self.list.setFixedWidth(210)
        self.reward.setFixedWidth(210)
        row.addLayout(left)
        row.addLayout(right, 1)
        self.add_widget(self.note)
        self.add_card(self.tr('Bingo cards'), content)
        self.reward.activated.connect(self.show_cards)
        self.list.currentItemChanged.connect(self.show_card)
        self.table.itemSelectionChanged.connect(self.show_tsums)
        self.reload()

    @property
    def name(self):
        return 'Bingo'

    def showEvent(self, event):
        super().showEvent(event)
        self.reload()

    def reload(self):
        self.book = bingo.Book(self.folder)
        self.note.setText(self.tr('Your cards appear here after the task Bingo Missions has read them.')
                          if not self.book.cards else
                          self.tr('The task Bingo Missions reads more cards and plays them.'))
        self.show_cards()

    def show_cards(self, _=None):
        """Those that were read first."""
        item = self.list.currentItem()
        last = item.data(Qt.UserRole) if item else None
        self.list.clear()
        cards = bingo.choose(self.book.cards, {}, self.reward.currentData())
        cards.sort(key=lambda card: str(card['number']) not in self.book.missions)
        for card in cards:
            read = '' if str(card['number']) in self.book.missions else '\n' + self.tr('Not read yet')
            item = QListWidgetItem(f"{card['number']}  {'★' * card['stars']}\n{self.prize(card)}{read}")
            item.setData(Qt.UserRole, card['number'])
            self.list.addItem(item)
        numbers = [card['number'] for card in cards]
        self.list.setCurrentRow(numbers.index(last) if last in numbers else 0)
        if not cards:
            self.show_card(None)

    def prize(self, card):
        title = next((title for title, reward in REWARDS.items() if reward == card['reward']), None)
        return self.tr(title) if title and card['reward'] != 'tsum' else self.tr(card['text'])  # the name of the Tsum

    def missions(self):
        item = self.list.currentItem()
        missions = self.book.missions.get(str(item.data(Qt.UserRole)), []) if item else []
        return sorted(missions, key=lambda mission: mission['number'])

    def show_card(self, item, _=None):
        missions = self.missions() if item else []
        self.table.clearSelection()
        self.table.setRowCount(len(missions))
        for row, mission in enumerate(missions):
            style = self.tr(STYLES[bingo.STYLES[mission['goal']]])
            anyone = self.tr('Any') if not mission['condition'] else str(len(mission['tsums']))
            words = mission['short'] if mission['text'] else describe(  # from the table: in the user's language
                mission['goal'], mission['scope'], mission['condition'], self.tr)
            cells = (str(mission['number']), words, f"{mission['progress']:,} / {mission['amount']:,}", style,
                     anyone)
            for column, text in enumerate(cells):
                cell = QTableWidgetItem(text)
                cell.setToolTip(mission['text'] or words)
                self.table.setItem(row, column, cell)
        self.show_tsums()

    def show_tsums(self):
        """Those that fit the selected mission, or without one, those that fit the most missions of the card."""
        missions, rows = self.missions(), self.table.selectionModel().selectedRows()
        self.tsums.clear()
        selected = missions[rows[0].row()] if rows and rows[0].row() < len(missions) else None
        fitting = dict(self.book.fitting(self.list.currentItem().data(Qt.UserRole))) if missions else {}
        if selected:
            names = sorted(selected['tsums'], key=lambda name: -fitting[name])
            self.about.setText(self.tr('Tsums that fit mission {number}, and how many missions of this card they fit:')
                               .format(number=selected['number']))
        else:
            names = list(fitting)
            self.about.setText(self.tr('Tsums that fit the most missions of this card:') if missions else '')
        for name in names[:MOST_TSUMS]:
            self.tsums.addItem(QListWidgetItem(QIcon(str(self.folder / f'{name}.png')), str(fitting[name])))
