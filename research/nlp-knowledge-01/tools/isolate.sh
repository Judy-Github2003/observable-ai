#!/bin/bash
# Build a disposable Debian 12 chroot and run one isolated experiment phase.
# Codex, 2026-12-01.
set -euo pipefail
[ "$#" = 5 ] || { echo 'usage: isolate.sh DEBS PREPARED PHASE EXPORT HOST_CANARY' >&2; exit 2; }
debs=$(realpath -- "$1")
prepared=$(realpath -- "$2")
phase=$3
export_dir=$(realpath -m -- "$4")
canary=$(realpath -- "$5")
[ -f "$canary" ]
case "$phase" in probe|teach|evaluate) ;; *) exit 2;; esac
[ "$EUID" -eq 0 ]
[ ! -e "$export_dir" ]
jail=$(mktemp -d /tmp/nlpk01-root.XXXXXXXX)
cleanup() {
    case "$jail" in /tmp/nlpk01-root.*) find "$jail" -depth -delete;; esac
}
trap cleanup EXIT
relative=$(find "$prepared" -type l -print -quit)
[ -z "$relative" ]

pins=(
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

mkdir -p "$jail"/{app,native,inputs,state,out}
cp -r -- "$prepared/app/." "$jail/app/"
cp -r -- "$prepared/native/." "$jail/native/"
case "$phase" in
    probe) ;;
    teach)
        cp -- "$prepared/inputs/train.json" "$prepared/inputs/lessons.json" "$jail/inputs/"
        ;;
    evaluate)
        cp -- "$prepared/inputs/questions.json" "$prepared/inputs/intervention.json" \
            "$prepared/inputs/probe_paths.json" "$jail/inputs/"
        cp -r -- "$prepared/state/." "$jail/state/"
        ;;
esac
chmod 0755 "$jail"
for system in "$jail/usr" "$jail/lib" "$jail/lib64"; do
    [ ! -d "$system" ] || chmod -R a+rX,go-w "$system"
done
chmod -R a+rX,go-w "$jail/app" "$jail/native" "$jail/inputs"
chown -R 65534:65534 "$jail/state" "$jail/out"
chmod 0700 "$jail/state" "$jail/out"

host_net=$(readlink /proc/self/ns/net)
timeout -k 10s 300s unshare --net --ipc --pid --mount --mount-proc --fork --kill-child --propagation private \
    /bin/bash -c '
        set -e
        local_net=$(readlink /proc/self/ns/net)
        [ "$local_net" != "$3" ]
        printf "namespaces host=%s guest=%s\n" "$3" "$local_net"
        exec env -i PATH=/usr/bin:/bin LANG=C.UTF-8 \
            /usr/sbin/chroot --userspec=65534:65534 --groups=65534 "$1" \
            /usr/bin/python3.11 -I -B -S /app/isolated_student.py "$2" "$4"
    ' nlpk-namespace "$jail" "$phase" "$host_net" "$canary"

mkdir -- "$export_dir"
cp -r -- "$jail/out/." "$export_dir/"
if [ "$phase" = teach ]; then
    mkdir "$export_dir/state"
    cp -r -- "$jail/state/." "$export_dir/state/"
fi
