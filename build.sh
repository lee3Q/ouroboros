set -eu
d=$(dirname "$0")
export GIT_AUTHOR_NAME=Fixture GIT_COMMITTER_NAME=Fixture GIT_AUTHOR_EMAIL=fixture@invalid GIT_COMMITTER_EMAIL=fixture@invalid
set -- $(head -12 "$d/pins"|cut -d' ' -f2)
base=$1
shift
cur=$base
for s do
  git merge-base "$base" "$s"
  tree=$(git merge-tree --write-tree "$cur" "$s") || { echo "$tree"; exit 1; }
  echo "$s $tree"
  cur=$(git commit-tree "$tree" -p "$cur" -p "$s" -m scratch)
done
git switch --detach "$cur"
