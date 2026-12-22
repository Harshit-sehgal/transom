for i in 1 2 3 4 5 6; do date +%T; ss -tunap 2>/dev/null | tail -n +2 | awk '{print $1,$2,$6,$7}'; sleep 6; done
