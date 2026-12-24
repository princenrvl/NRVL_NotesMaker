"""Start of the bundled program: the app runs it without arguments; with files it converts them."""
import sys

from notesmaker import cli, server, tools

if __name__ == "__main__":
    if sys.stdout is None:  # a Windows app has no console, so messages and errors go to a file
        tools.DATA.mkdir(parents=True, exist_ok=True)
        sys.stdout = sys.stderr = open(tools.DATA / "log.txt", "w", encoding="utf-8", buffering=1)
    sys.exit(cli.main() if len(sys.argv) > 1 else server.main())
