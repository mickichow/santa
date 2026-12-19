#!/usr/bin/env bash
# Build a disposable test image from the Ubuntu CI runner. No registry or project code.
set -euo pipefail
root="$(mktemp -d)"
trap 'rm -rf "$root"' EXIT
mkdir -p "$root/usr/bin" "$root/usr/lib" "$root/usr/share" "$root/tmp"
chmod 755 "$root"
# The distribution's PHP runtime uses the system time zone database.
cp -a /usr/share/zoneinfo "$root/usr/share/"
stdlib="$(/usr/bin/python3 -I -c 'import sysconfig; print(sysconfig.get_path("stdlib"))')"
cp -a "$stdlib" "$root/usr/lib/"
cp -L /usr/bin/python3 "$root/usr/bin/python3"
for tool in node php; do
    cp -L "$(command -v "$tool")" "$root/usr/bin/$tool"
done
# Resolve dependencies of installed runner binaries only.
for binary in "$root"/usr/bin/* "$stdlib"/lib-dynload/*.so; do
    ldd "$binary"
done | awk '/=> \// { print $3 } /^[[:space:]]*\// { print $1 }' | sort -u |
while read -r library; do
    cp -L --parents "$library" "$root"
done
tar -C "$root" -cf - . | docker import -c 'ENV PATH=/usr/bin:/bin' -
