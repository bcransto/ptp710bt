# Runs on the machine the printer is attached to, over SSH.
# First line of input is the length, the rest is the label text.
IFS= read -r len
text=$(cat)
len=$(printf %s "$len" | tr -d ' ' | tr A-Z a-z)
case $len in
  ''|auto) ptp710 text -- "$text" ;;
  *[!0-9.]*) echo "Length must be a number of mm, or auto (got: $len)" >&2; exit 1 ;;
  *) ptp710 text -l "$len" -- "$text" ;;
esac
