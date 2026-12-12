#!/bin/sh
# Practical check of lab 4 service: builds, starts the stack,
# verifies load balancing across worker replicas, scales workers up.
set -eu
cd "$(dirname "$0")"

URL=${URL:-http://localhost:8090}

echo "== Building and starting the stack (3 worker replicas) =="
docker compose up -d --build --scale worker=3

echo "== Waiting for the balancer =="
i=0
until curl -sf "$URL/healthz" >/dev/null; do
    i=$((i + 1))
    [ "$i" -ge 60 ] && { echo "service did not start"; exit 1; }
    sleep 1
done

echo "== Sending 9 tasks through the balancer =="
for n in 1 2 3 4 5 6 7 8 9; do
    id=$(curl -sf -X POST "$URL/task" -H 'Content-Type: application/json' \
         -d "{\"data\": \"task $n\"}" | sed -n 's/.*"task_id": *"\([0-9a-f]*\)".*/\1/p')
    sleep 0.3
    curl -sf "$URL/result/$id"
    echo
done

echo "== Scaling workers up to 5 replicas =="
docker compose up -d --scale worker=5
sleep 3

echo "== Sending 10 more tasks =="
for n in 10 11 12 13 14 15 16 17 18 19; do
    id=$(curl -sf -X POST "$URL/task" -H 'Content-Type: application/json' \
         -d "{\"data\": \"task $n\"}" | sed -n 's/.*"task_id": *"\([0-9a-f]*\)".*/\1/p')
    sleep 0.3
    curl -sf "$URL/result/$id"
    echo
done

echo "== Distinct workers that handled the tasks =="
echo "(compare 'worker' fields above with: docker compose ps worker)"
