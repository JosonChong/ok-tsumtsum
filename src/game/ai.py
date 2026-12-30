"""Asks Claude about pictures of the game, through the Claude Code on this computer and the user's own sign-in."""
import base64
import json
import logging
import shutil
import subprocess
import tempfile

import cv2

logger = logging.getLogger(__name__)

CHEAP = 'claude-haiku-5-5'
ABOUT = 'You help a program play Disney Tsum Tsum (Japanese version). Answer only with the structured output.'
HIDDEN = getattr(subprocess, 'CREATE_NO_WINDOW', 0)


class AIError(Exception):
    pass


def command(schema, model):
    claude = shutil.which('claude')
    if not claude:
        raise AIError('Claude Code is not installed. The app needs it to read missions.')
    # Nothing of the user's own setup, and no tools: it only looks at the pictures and answers.
    return [claude, '-p', '--model', model, '--input-format', 'stream-json', '--output-format', 'stream-json',
            '--verbose', '--tools', '', '--strict-mcp-config', '--setting-sources', '', '--system-prompt', ABOUT,
            '--json-schema', json.dumps(schema)]


def ask(pictures, text, schema, model=CHEAP, timeout=180):
    """The answer in the form of the schema."""
    content = [{'type': 'image', 'source': {'type': 'base64', 'media_type': 'image/png', 'data':
                base64.b64encode(cv2.imencode('.png', picture)[1]).decode()}} for picture in pictures]
    message = {'type': 'user', 'message': {'role': 'user', 'content': [*content, {'type': 'text', 'text': text}]}}
    with tempfile.TemporaryDirectory() as folder:  # not the project's, whose files it would read
        try:
            done = subprocess.run(command(schema, model), input=json.dumps(message) + '\n', cwd=folder, timeout=timeout,
                                  capture_output=True, text=True, encoding='utf-8', creationflags=HIDDEN)
        except subprocess.TimeoutExpired:
            raise AIError('Claude did not answer in time.') from None
    return answer(done.stdout, done.stderr)


def answer(output, errors=''):
    for line in reversed(output.splitlines()):
        try:
            result = json.loads(line)
        except ValueError:
            continue
        if isinstance(result, dict) and result.get('type') == 'result':
            if isinstance(result.get('structured_output'), dict):
                return result['structured_output']
            errors = str(result.get('result') or result.get('subtype'))
            break
    logger.error('No answer: %s', errors.strip()[-500:])
    raise AIError('Claude could not answer. Is Claude Code signed in? See the log.')
