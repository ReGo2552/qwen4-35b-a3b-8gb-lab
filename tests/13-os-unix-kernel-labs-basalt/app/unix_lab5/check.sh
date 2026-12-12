#!/bin/sh
# Проверка модуля tsulab_zero: устройство читается и содержит только нули.
# Запускать от root после `sudo insmod tsulab_zero.ko [major=N]`.
set -eu

MAJOR=${1:-240}
NODE=/dev/zero_blk

[ "$(id -u)" -eq 0 ] || { echo "нужны права root"; exit 1; }

mknod "$NODE" b "$MAJOR" 0 2>/dev/null || true
trap 'rm -f "$NODE"' EXIT

SIZE=65536

# Доля нулевых байт должна быть 100%.
NONZERO=$(dd if="$NODE" bs=4k count=16 2>/dev/null | tr -dc '\0' | wc -c)
TOTAL=$((SIZE))
if [ "$NONZERO" -eq "$TOTAL" ]; then
	echo "OK: $TOTAL/$TOTAL нулевых байт — устройство работает как /dev/zero"
else
	echo "FAIL: только $NONZERO из $TOTAL нулевых байт"
	exit 1
fi

# Сравнение с настоящим /dev/zero по контрольной сумме.
A=$(dd if="$NODE" bs=1M count=1 2>/dev/null | md5sum | cut -d' ' -f1)
B=$(dd if=/dev/zero bs=1M count=1 2>/dev/null | md5sum | cut -d' ' -f1)
[ "$A" = "$B" ] && echo "OK: md5 совпадает с /dev/zero ($A)"

# Операция записи должна завершаться ошибкой (устройство без хранилища).
if dd if=/dev/zero of="$NODE" bs=4k count=1 2>/dev/null; then
	echo "ВНИМАНИЕ: запись не была отклонена"
else
	echo "OK: запись отклонена, как и положено устройству без хранилища"
fi
