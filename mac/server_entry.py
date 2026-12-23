"""Start of the bundled program: the app window runs it without arguments; with files it converts them."""
import sys

from notesmaker import cli, server

if __name__ == "__main__":
    sys.exit(cli.main() if len(sys.argv) > 1 else server.main())
