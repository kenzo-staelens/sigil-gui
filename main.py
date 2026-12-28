"""Run the sigil repository UI from this folder: python3 main.py [--host H] [--port P] [--data DIR]. Logic: sigil_ui/cli.py."""

import sys

from sigil_ui.cli import main

if __name__ == '__main__':
    sys.exit(main())
