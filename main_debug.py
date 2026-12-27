import ok

from src.config import config
from src.gui import greyed
from src.gui import greyed

if __name__ == '__main__':
    # Debug mode: OCR boxes drawn on an overlay, failure screenshots kept in screenshots/.
    config['debug'] = True
    # Local developer connection (127.0.0.1 only, random token in logs/mcp): lets Claude
    # reload edited tasks, run them and take screenshots without restarting the app.
    config['mcp'] = {**(config.get('mcp') or {}), 'enabled': True}
    greyed.install()
    greyed.install()
    ok.OK(config).start()
