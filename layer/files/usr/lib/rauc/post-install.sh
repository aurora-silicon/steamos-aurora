#!/bin/bash
# SPDX-License-Identifier: MIT
# RAUC post-install handler for SteamOS on a Mac, in place of SteamOS's own
# while the Aurora layer is merged. It does SteamOS's update steps with
# SteamOS's tools: the other slot's efi partition and boot configuration, its
# /var synced from this one, its migrations (steamos-finalize-install). In
# place of SteamOS's bootloader step, which on this build writes the Steam
# Frame's boot firmware, it sets the slot up with the Aurora layer built for
# the new SteamOS build. The new slot is marked to boot only if all of it worked.
#
# layer/valve-interfaces pins the SteamOS scripts this follows.
set -euo pipefail

log() { echo "steamos-aurora post-install: $*" >&2; }
fail() { log "$*"; exit 1; }
here=/usr/lib/steamos-aurora
partsets=/dev/disk/by-partsets

# pre-install.sh stopped the active timers for the update. One that systemd-run
# made is gone once it has stopped, which is no reason to stop the update.
if [[ -e /run/rauc/active-timers ]]; then
  while read -r timer; do
    [[ -n $timer ]] || continue
    systemctl start "$timer" || log "warning: $timer does not start again"
  done < /run/rauc/active-timers
  rm -f /run/rauc/active-timers
fi

booted=$(steamos-bootconf this-image)
case $booted in
  A) target=B ;;
  B) target=A ;;
  *) fail "the booted slot is '$booted', not A or B" ;;
esac
log "booted $booted, setting up $target"
efi_dev=$(realpath "$partsets/$target/efi")
rootfs_dev=$(realpath "$partsets/$target/rootfs")
var_dev=$(realpath "$partsets/$target/var")
for device in "$efi_dev" "$rootfs_dev" "$var_dev"; do
  [[ -b $device ]] || fail "$device is not a block device"
done

work=$(mktemp -d /run/steamos-aurora-update.XXXXXX)
cleanup() {
  for mount in /mnt/var /mnt "$work/efi"; do
    mountpoint -q "$mount" && umount "$mount"
  done
  rm -rf -- "$work" /run/steamos-aurora/update-layer
}
trap cleanup EXIT

# The other slot's efi partition: partition sets (self and other swapped) and
# the root hash if the bundle has one; its boot configuration on the ESP.
mkdir "$work/efi"
mount "$efi_dev" "$work/efi"
if [[ ! -e $work/efi/SteamOS/partsets ]]; then
  mkdir -p "$work/efi/SteamOS/partsets"
  for name in all shared A B; do
    cp "/efi/SteamOS/partsets/$name" "$work/efi/SteamOS/partsets/$name"
  done
  cp "/efi/SteamOS/partsets/$target" "$work/efi/SteamOS/partsets/self"
  cp "/efi/SteamOS/partsets/$booted" "$work/efi/SteamOS/partsets/other"
fi
if [[ -e ${RAUC_UPDATE_SOURCE:-}/roothash ]]; then
  cp -f "$RAUC_UPDATE_SOURCE/roothash" "$work/efi/SteamOS/roothash"
fi
if [[ ! -e /esp/SteamOS/conf/$target.conf ]]; then
  steamos-bootconf --conf-dir /esp/SteamOS/conf create --image "$target" --set title "$target"
fi

# The other slot's /var: formatted, then synced from this one by SteamOS's
# holo-sync-var, which works on /mnt and /mnt/var.
label=$(e2label "$var_dev" || :)
mkfs.ext4 -q -F ${label:+-L "$label"} "$var_dev"
mount -o ro "$rootfs_dev" /mnt
mount "$var_dev" /mnt/var
/usr/lib/steamos/holo-sync-var all
mkdir -p /mnt/var/lib/steamos-atomupd
rm -f /mnt/var/lib/steamos-atomupd/rootfs.caibx
cp "$RAUC_BUNDLE_MOUNT_POINT/rootfs.img.caibx" /mnt/var/lib/steamos-atomupd/rootfs.caibx \
  || log "warning: no rootfs seed index for the next update"

# The Aurora layer for the new build, which pre-install.sh already got.
build=$(. /mnt/usr/lib/os-release && echo "$BUILD_ID")
layer=$("$here/fetch-layer" "$build") || fail "the update stays unfinished"
# No starts yet, as pre-install.sh left it: the slot isn't complete.
"$here/slot-setup" "$layer" /mnt /mnt/var "$work/efi" /esp 3
umount /mnt/var /mnt "$work/efi"

# SteamOS's migrations in the new slot, without its bootloader step.
steamos-chroot --partset "$target" -- steamos-finalize-install --no-boot-install

# The slot is complete. Give it its three starts, boot it next, and tell
# SteamOS a reboot finishes the update.
mount "$efi_dev" "$work/efi"
"$here/grubenv" "$work/efi/EFI/steamos/grubenv"
umount "$work/efi"
steamos-bootconf --image "$target" set-mode reboot
manifest=$(steamos-chroot --partset "$target" -- cat /etc/steamos-atomupd/manifest.json)
buildid=$(jq -r '.buildid | select(type == "string")' <<< "$manifest")
version=$(jq -r '.version | select(type == "string")' <<< "$manifest")
mkdir -p /run/steamos-atomupd
echo "$buildid-$version" > /run/steamos-atomupd/reboot_for_update
steamos-bootconf --image "$target" config --set title "SteamOS-$target${version:+-$version}${buildid:+-$buildid}"
echo "$booted" > /run/steamos-atomupd/holo-booted-slot-sync-trigger
log "SteamOS $build is ready in slot $target"
