"""Reads the setting definitions from the script's own settings.js, so an updated script brings
its new settings and skill types along without changes here."""
import json
import re

import quickjs

from src.game.host import UPSTREAM

# settings.js is a jQuery page; only its `settings` array and VERSION are needed.
PAGE_STUB = '''
var localStorage = {getItem: function () { return null; }, setItem: function () {}};
var __chain = new Proxy(function () {}, {
  get: function () { return __chain; }, apply: function () { return __chain; }});
var $ = __chain, console = {log: function () {}};
'''
# Titles that repeat or depend on their position on the original page.
NAMES = {
    'jpVersion': 'Japan Version',
    'specialScreenRatio': 'Special Screen Ratio (Long Screen)',
    'receiveAllHeartsMinWait': 'Receive All Hearts Every (min)',
    'receiveHeartsSkipFirst': 'One By One: Skip First Person',
    'receiveHeartsSkipRuby': 'One By One: Skip Ruby',
    'mailOpenMax': 'One By One: Max Times to Open Mailbox',
    'mailMinWait': 'One By One: Every (min)',
    'sendHeartsToZeroScore': 'Send Hearts: To 0 Score',
    'sendHeartsMaxRuntime': 'Send Hearts: Max Run Time (min)',
    'sendHeartsMinWait': 'Send Hearts: Every (min)',
}
NOTES = {
    'jpVersion': 'On: com.linecorp.LGTMTM (ツムツム). Off: com.linecorp.LGTMTMG (international).',
    'sendHeartsMaxRuntime': '0 = no limit, always starts from the first place.',
    'maxChain': 'Only with Better Playing off.',
    'skillWaitingTime': 'With Better Playing only for Burst bubbles and Pair Tsum.',
    'noSkillLastFeverSec': 'Leave it at 0 for Tsums with a script of their own.',
    'skillType': 'For Tsums the app has not seen yet. Those of single Tsums are on the page Tsums.',
    'tsumMonitorUrl': 'Called with GET while the script is alive. Empty = off.',
}

# Which task shows a setting, by the start of its key. Anything else is general (Tsum Tsum).
GROUPS = {
    # Pull Tsums buys boxes. The skill level is set per Tsum, on the page Tsums.
    'unused': ('autobuyBoxes', 'skillLevel'),
    'hearts': ('receive', 'claim', 'mail', 'record', 'sendHearts'),
    'play': ('pauseWhenCalc', 'clearBubbles', 'useFan', 'bonus', 'maxChain', 'skill', 'noSkill', 'handleLong',
             'unlockLevel'),
}


class Setting:
    def __init__(self, raw):
        self.key = raw['key']
        self.default = raw['default']
        self.group = next((g for g, starts in GROUPS.items() if self.key.startswith(starts)), 'general')
        self.developer = bool(raw.get('dev_mode'))
        self.min, self.max = raw.get('min'), raw.get('max')
        title = re.sub(r'<[^>]+>', '', raw['title']).strip()
        self.name = NAMES.get(self.key, title.rstrip('?'))
        self.options = {o['title']: o['key'] for o in raw.get('dropdown') or []}
        # What a task offers: a skill of a single Tsum belongs to that Tsum.
        self.choices = [title for title, key in self.options.items()
                        if self.key != 'skillType' or not key.startswith('block_') or key == 'block_pair_tsum']
        parts = []
        if self.min is not None:
            parts.append(f'{self.min}–{self.max}' + '.' * (self.key in NOTES))
        if self.key in NOTES:
            parts.append(NOTES[self.key])
        self.description = ' '.join(parts)

    def to_ui(self, value):
        """Script value -> what the settings page shows."""
        return next((title for title, key in self.options.items() if key == value), value)

    def to_script(self, value):
        if self.options:
            return self.options.get(value, self.default)
        if isinstance(self.default, bool):
            return bool(value)
        if isinstance(self.default, (int, float)):
            value = max(value, self.min) if self.min is not None else value
            return min(value, self.max) if self.max is not None else value
        return str(value).strip()


def load():
    """(script version, [Setting])"""
    context = quickjs.Context()
    context.eval(PAGE_STUB)
    context.eval((UPSTREAM / 'settings.js').read_text('utf-8'))
    groups = json.loads(context.eval('JSON.stringify(settings)'))
    found = [Setting(raw) for group in groups for raw in group if 'key' in raw and 'default' in raw]
    names = [s.name for s in found]
    if repeated := {n for n in names if names.count(n) > 1}:
        raise ValueError(f'settings share a name, add them to NAMES: {repeated}')
    return context.eval('VERSION'), found
