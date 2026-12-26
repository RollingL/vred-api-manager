#!/bin/sh
# Finder opens this executable in Terminal. Keep the working directory independent of Finder.
cd -P "$(dirname "$0")" || exit 1
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
if command -v python3 >/dev/null 2>&1 && python3 -I -B -c 'import sys; sys.exit(sys.version_info < (3,9))' 2>/dev/null; then
    exec python3 -I -B -X utf8 mac.py "$@"
fi
printf '%s\n' '需要 Python 3.9 或更高版本。请安装 Python 3 后重新打开。' 'https://www.python.org/downloads/macos/'
printf '按回车退出…'
read -r reply
exit 1
