"""Run the sigil repository UI:  py main.py [--host H] [--port P] [--data DIR]"""

from sigil_ui.bootstrap import ensure_dependencies
from sigil_ui.config import Settings


def main() -> None:
    settings = Settings.from_args()
    ensure_dependencies()
    # imported late: these need sigil/pyyaml, which may only exist after bootstrap
    from sigil_ui.web.server import serve

    serve(settings)


if __name__ == '__main__':
    main()
