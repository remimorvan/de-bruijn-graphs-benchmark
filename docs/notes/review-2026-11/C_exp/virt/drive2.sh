#!/bin/bash
port=$1; shift; ISQL=/Users/rmorvan/research/de-bruijn-graphs-benchmark/code/tools/virtuoso/bin/isql
for f in "$@"; do echo "=== $f"; $ISQL 127.0.0.1:$port dba dba BANNER=OFF VERBOSE=OFF PROMPT=OFF ECHO=OFF ERRORS=STDOUT < $f; done
