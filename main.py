import ok

from src.config import config
from src.gui import greyed

if __name__ == '__main__':
    greyed.install()
    ok.OK(config).start()
