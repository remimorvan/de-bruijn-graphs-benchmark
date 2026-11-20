#!/bin/bash
curl -s --max-time 240 "http://localhost:$1/" -H "Authorization: Bearer $2" -H "Accept: text/tab-separated-values" --data-urlencode "query@$3" -o "$3.tsv"; echo rc=$?
