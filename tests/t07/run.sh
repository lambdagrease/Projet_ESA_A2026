#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")/../.."
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
for board in bas haut borne; do
    cp "stm32_$board/Core/Inc/gestion_led.h" "$tmp/"
    cp "stm32_$board/Core/Inc/led_config.h" "$tmp/"
    gcc -std=c11 -Wall -Wextra -Werror -Itests/t07/mock -I"$tmp" \
        "stm32_$board/Core/Src/gestion_led.c" tests/t07/test_led.c -o "$tmp/test"
    "$tmp/test"
done
python3 -m unittest discover -s tests/t07 -p 'test_*.py'
