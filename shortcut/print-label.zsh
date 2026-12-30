# First line of input is the length, the rest is the label text.
IFS= read -r len
text=$(cat)
len=${len// /}
if [[ -z $len || ${len:l} == auto ]]; then
  ~/.local/bin/label -- "$text"
elif [[ $len == <->(|.<->) ]]; then
  ~/.local/bin/label -l "$len" -- "$text"
else
  echo "Length must be a number of mm, or auto (got: $len)" >&2
  exit 1
fi
