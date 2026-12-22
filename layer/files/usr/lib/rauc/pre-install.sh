#!/bin/bash
# SPDX-License-Identifier: MIT
# RAUC pre-install handler for SteamOS on a Mac, in place of SteamOS's own
# while the Aurora layer is merged. It gets the Aurora layer for the new
# SteamOS build before RAUC marks the other slot bad and writes it: without
# one the new slot could not start, and the SteamOS in it, which the Mac falls
# back to, would be gone for nothing. Then it does what SteamOS's own does. Last
# it takes the other slot's starts away: from the first write until
# post-install.sh is done, and for good if the update stops in between, that
# slot can't start. RAUC's mark on the ESP tells steamcl, but the booted slot's
# GRUB can't read it.
#
# layer/valve-interfaces pins the SteamOS script this follows.
set -euo pipefail

log() { echo "steamos-aurora pre-install: $*" >&2; }
here=/usr/lib/steamos-aurora

# The bundle's signed manifest has the build ID as the update's version.
build=$(sed -n '/^\[update\]$/,/^\[/s/^version=//p' "$RAUC_BUNDLE_MOUNT_POINT/manifest.raucm" || :)
if [[ -n $build ]]; then
  layer=$("$here/fetch-layer" "$build") \
    || { log "SteamOS $build is not installed; the other slot stays as it is"; exit 1; }
  log "the Aurora layer for SteamOS $build is in $layer"
else
  # post-install.sh looks again, in the new SteamOS itself.
  log "warning: the update does not name its build"
fi

# SteamOS's steps. No timer runs during the update; post-install.sh starts them
# again. SteamOS refuses an update when one doesn't stop, but leaves the others
# off until a restart.
timers=/run/rauc/active-timers
: > "$timers"
refuse() { # REASON: with the timers it stopped running again
  local timer
  while read -r timer; do
    systemctl start "$timer" || log "warning: $timer does not start again"
  done < "$timers"
  rm -rf -- "$timers" /run/steamos-aurora/update-layer
  log "$1; the other slot stays as it is"
  exit 1
}
while read -r timer _; do
  [[ -n $timer ]] || continue
  systemctl stop "$timer" > /dev/null || refuse "$timer does not stop"
  echo "$timer" >> "$timers"
done < <(systemctl list-units --full --no-legend --type=timer --state=active)

booted=$(steamos-bootconf this-image) || refuse "SteamOS does not say which slot is booted"
case $booted in
  A) other=B ;;
  B) other=A ;;
  *) refuse "the booted slot is '$booted', not A or B" ;;
esac
# RAUC doesn't write to a mounted slot either, but it looks only after this
# handler, when the slot's starts are gone.
rootfs=$(realpath -e "/dev/disk/by-partsets/$other/rootfs") || refuse "slot $other has no root file system"
! mounted=$(findmnt --noheadings --output TARGET --source "$rootfs") || refuse "slot $other is mounted on ${mounted//$'\n'/ and }"

# GRUB starts a slot by itself only if it has starts left (grub-config).
# post-install.sh gives them back when the slot is complete.
take_starts() {
  local efi status=0
  efi=$(mktemp -d /run/steamos-aurora-efi.XXXXXX) || return
  if mount "/dev/disk/by-partsets/$other/efi" "$efi"; then
    # Before SteamOS's first update slot B has nothing to start.
    [[ ! -e $efi/EFI/steamos ]] || "$here/grubenv" "$efi/EFI/steamos/grubenv" tries=3 || status=1
    umount "$efi" || log "warning: $efi stays mounted"
  else
    status=1
  fi
  rmdir "$efi" || :
  return "$status"
}
# Nothing that can refuse the update may follow: a slot that stays as it is
# keeps its starts.
take_starts || refuse "its starts can't be taken away"
# From here on an earlier update no longer waits for a restart.
rm -f /run/steamos-atomupd/{reboot_for_update,holo-booted-slot-sync-trigger}
