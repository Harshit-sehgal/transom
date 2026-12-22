p=$(wine winedbg --command "info proc" 2>/dev/null | tr -d '\r' | grep -i "dia.exe" | head -1 | awk '{print $1}'); echo "pid $p"
for n in 1 2 3; do printf 'attach 0x%s\nbt all\ndetach\nquit\n' "$p" > /tmp/c; timeout 60 wine winedbg --file /tmp/c 2>/dev/null | tr -d '\r' > logs/bt$n.txt; sleep 4; done
