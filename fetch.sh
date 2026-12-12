set -euo pipefail
export GIT_DIR=$PWD/objects.git
git fetch -q --no-tags https://github.com/Q00/ouroboros.git $(head -1 pins|cut -d' ' -f2)
git fetch -q --no-tags https://github.com/lee3Q/ouroboros.git $(tail -n+2 pins|cut -d' ' -f2)
