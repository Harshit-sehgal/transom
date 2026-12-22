# deleting an AppContainer profile must not delete through a Linux symlink or a junction
O=/tmp/outside; mkdir $O; echo keep > $O/file; P="$WINEPREFIX/drive_c/users/$(id -un)/AppData/Local/Packages/dia.check.Profile2"
wine wine/checks/profilelink.exe make; ls -d "$P/AC" || exit 1; ln -s $O "$P/AC/unixlink"; ln -s $O/file "$P/AC/filelink"
wine wine/checks/profilelink.exe del; r=$?
[ "$(cat $O/file)" = keep ] && echo "ok   file outside is kept" || { echo "FAIL file outside is gone"; r=9; }
rm -rf "$P"; wineserver -k; echo "done, $r failures"; exit $r
