"""`python -m app`으로 서버를 띄운다. `--reload`는 개발용이다."""

import sys

from app.server import run, run_with_reload

if __name__ == "__main__":
    if "--reload" in sys.argv[1:]:
        run_with_reload()
    else:
        run()
