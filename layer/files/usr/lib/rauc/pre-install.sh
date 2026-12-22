#!/bin/bash
# SPDX-License-Identifier: MIT
# RAUC pre-install handler for SteamOS on a Mac, in place of SteamOS's own
# while the Aurora layer is merged. It gets the Aurora layer for the new
# SteamOS build before RAUC marks the other slot bad and writes it: without
# one the new slot could not start, and the SteamOS in it, which the Mac falls
# back to, would be gone for nothing. Then it does what SteamOS's own does.
#
# layer/valve-interfaces pins the SteamOS script this follows.
set -euo pipefail

log() { echo "steamos-aurora pre-install: $*" >&2; }

# The bundle's signed manifest has the build ID as the update's version.
build=$(sed -n '/^\[update\]$/,/^\[/s/^version=//p' "$RAUC_BUNDLE_MOUNT_POINT/manifest.raucm" || :)
if [[ -n $build ]]; then
  layer=$(/usr/lib/steamos-aurora/fetch-layer "$build") \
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
while read -r timer _; do
  [[ -n $timer ]] || continue
  if ! systemctl stop "$timer" > /dev/null; then
    while read -r stopped; do systemctl start "$stopped" || :; done < "$timers"
    rm -rf -- "$timers" /run/steamos-aurora/update-layer
    log "$timer does not stop; the other slot stays as it is"
    exit 1
  fi
  echo "$timer" >> "$timers"
done < <(systemctl list-units --full --no-legend --type=timer --state=active)
# From here on an earlier update no longer waits for a restart.
rm -f /run/steamos-atomupd/{reboot_for_update,holo-booted-slot-sync-trigger}
