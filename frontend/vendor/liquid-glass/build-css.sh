#!/bin/sh
# Regenerate only when updating the vendored kit. Keep Tailwind and its reset out of the app.
set -eu
cd "$(dirname "$0")"
temp=$(mktemp -d)
trap 'rm -rf "$temp"' EXIT
cp ./*.tsx utilities.input.css "$temp/"
npm install --prefix "$temp" --no-audit --no-fund --no-save @tailwindcss/cli@4.3.5 tailwindcss@4.3.5
"$temp/node_modules/.bin/tailwindcss" -i "$temp/utilities.input.css" -o utilities.css --minify
