#!/bin/bash
# Codex, 2026-12-02. Use prior pinned Debian packages in an ephemeral CLI jail.
set -euo pipefail
[ "$#" -ge 2 ] && [ "$#" -le 3 ]
debs=$(realpath -- "$1")
prepared=$(realpath -- "$2")
stage=${3:-}
[ "$EUID" -eq 0 ]
[ -d "$prepared/app" ]
jail=$(mktemp -d /tmp/ss01-transport.XXXXXXXX)
cleanup() {
    case "$jail" in /tmp/ss01-transport.*) find "$jail" -depth -delete;; esac
}
trap cleanup EXIT
[ -z "$(find "$prepared" -type l -print -quit)" ]
pins=(
  'a8d78b40e9b4e422224aeebfe0e4dfc243f6acf3532490b0c05480d4283d41e2 libsqlite3-0_3.40.1-2+deb12u2_amd64.deb'
  'b5f855ab922dfcd5d1a3223b2118c3dae13ffc7751b0cd5dc24740386323a33a python3.11-minimal_3.11.2-6+deb12u9_amd64.deb'
  '69f41cfa3f4ba17284e538f843069d7529c53c207d2ae17a5b02785944870e33 libpython3.11-minimal_3.11.2-6+deb12u9_amd64.deb'
  '10f13e000ee757f5f2d2d3569f9e30546214a0c850acd78695feae373bfa3e53 libpython3.11-stdlib_3.11.2-6+deb12u9_amd64.deb'
  'cae5ded666d8573dd33060bc66fbac21eea8b101a6b56e2af8bd590fcfa65d79 libexpat1_2.5.0-1+deb12u5_amd64.deb'
  'cb4784740daa9b3b0eaea2b444bbefa686794afbbf3d678d238c1fd9875f2efd libssl3_3.0.22-1~deb12u2_amd64.deb'
)
for pin in "${pins[@]}"; do
    read -r digest name <<< "$pin"
    file="$debs/$name"
    printf '%s  %s\n' "$digest" "$file" | sha256sum --check --status
    dpkg-deb --extract "$file" "$jail"
done

# Copy only dynamic dependencies resolved on the existing Debian host.
# Optional unused stdlib extension dependencies can be absent.
while IFS= read -r lib; do
    [ -f "$lib" ] && (cd "$jail" && cp --dereference --parents -- "$lib" .)
done < <(
    for binary in "$jail/usr/bin/python3.11" "$jail"/usr/lib/python3.11/lib-dynload/*.so; do
        ldd "$binary" 2>/dev/null || true
    done | awk '/=> \// {print $3} /^\s*\// {print $1}' | sort -u
)
loader=$(ldd "$jail/usr/bin/python3.11" | sed -n 's/^[[:space:]]*\(\/[^ ]*ld-linux[^ ]*\).*/\1/p')
[ -f "$loader" ]
(cd "$jail" && cp --dereference --parents -- "$loader" .)


mkdir -p "$jail"/{app,state}
cp -r -- "$prepared/app/." "$jail/app/"
if [ -d "$prepared/state" ]; then
    cp -r -- "$prepared/state/." "$jail/state/"
fi
chmod 0755 "$jail"
chmod -R a+rX,go-w "$jail/app" "$jail/state"
for system in "$jail/usr" "$jail/lib" "$jail/lib64"; do
    [ ! -d "$system" ] || chmod -R a+rX,go-w "$system"
done
host_net=$(readlink /proc/self/ns/net)
timeout -k 5s 60s unshare --net --ipc --pid --mount --mount-proc --fork --kill-child --propagation private \
    /bin/bash -c '
        set -e
        local_net=$(readlink /proc/self/ns/net)
        [ "$local_net" != "$3" ]
        printf "namespaces host=%s guest=%s\n" "$3" "$local_net" >&2
        arguments=(--parent-path /app --solver-path /app --host-canary "$2")
        if [ -n "$4" ]; then
            arguments+=(--stage "$4")
        fi
        if [ -f "$1/state/native-observations.sqlite" ]; then
            arguments+=(--source /state/native-observations.sqlite)
        fi
        exec env -i PATH=/usr/bin:/bin LANG=C.UTF-8 /usr/sbin/chroot \
            --userspec=65534:65534 --groups=65534 "$1" /usr/bin/python3.11 -I -B -S \
            /app/offline_transport.py "${arguments[@]}"
    ' ss01-namespace "$jail" "$prepared/app/offline_transport.py" "$host_net" "$stage"
