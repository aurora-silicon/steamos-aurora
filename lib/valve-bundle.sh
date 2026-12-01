#!/bin/bash
# Valve SteamOS RAUC bundles: split, verify against a pinned CA, read the
# manifest and rebuild the root filesystem. Sourced by tools/fetch-steamos and
# the first-boot installer. Bundles are "plain" RAUC bundles: a squashfs, then
# a detached DER CMS signature over it, then the signature's length as an
# 8-byte big-endian integer.

# Hosts Valve publishes SteamOS images on.
VALVE_HOSTS_RE='^https://(steamdeck-images|holo-images)\.steamos\.cloud/'
# A mirror of them: an http(s) base URL that serves Valve's paths, from a LAN
# or a test's cache. It is trusted for nothing: the bundle's signature, every
# chunk's hash and the rebuilt root filesystem's digest are checked as for Valve.
VALVE_MIRROR_RE='^https?://[A-Za-z0-9.-]+(:[0-9]+)?(/[A-Za-z0-9._~/-]*)?$'

# valve_url URL: URL from $VALVE_MIRROR instead of Valve's host, when set.
valve_url() {
  if [[ -n ${VALVE_MIRROR:-} ]]; then
    [[ $VALVE_MIRROR =~ $VALVE_MIRROR_RE ]] || valve_die "not an http(s) mirror: $VALVE_MIRROR"
    echo "${VALVE_MIRROR%/}/${1#https://*/}"
  else
    echo "$1"
  fi
}

valve_die() {
  echo "valve-bundle: $*" >&2
  exit 1
}

# valve_split BUNDLE DIR: writes DIR/bundle.sqfs and DIR/bundle.sig.der.
valve_split() {
  local bundle=$1 dir=$2 size siglen payload
  size=$(stat -c %s "$bundle")
  (( size > 8 )) || valve_die "bundle too small"
  siglen=$(tail -c 8 "$bundle" | od -An -t u8 --endian=big | tr -d ' ')
  [[ $siglen =~ ^[0-9]+$ ]] && (( siglen > 0 && siglen < 65536 && siglen + 8 < size )) \
    || valve_die "bad signature length"
  payload=$(( size - 8 - siglen ))
  head -c "$payload" "$bundle" > "$dir/bundle.sqfs"
  tail -c $(( siglen + 8 )) "$bundle" | head -c "$siglen" > "$dir/bundle.sig.der"
}

# valve_verify DIR CA: the signature must chain to the pinned CA and cover the
# exact squashfs bytes.
valve_verify() {
  local dir=$1 ca=$2
  openssl cms -verify -binary -inform DER -in "$dir/bundle.sig.der" \
    -content "$dir/bundle.sqfs" -CAfile "$ca" -purpose any -out /dev/null 2>"$dir/verify.log" \
    || valve_die "signature does not verify against $ca (see $dir/verify.log)"
}

# valve_manifest DIR KEY: one value from the verified manifest, by
# "section.key", for example "update.compatible" or "image.rootfs.sha256".
valve_manifest() {
  local dir=$1 want=$2
  awk -v want="$want" '
    /^\[.*\]$/ { section = substr($0, 2, length($0) - 2); next }
    /=/ {
      key = substr($0, 1, index($0, "=") - 1)
      if (section "." key == want) { print substr($0, index($0, "=") + 1); found = 1; exit }
    }
    END { exit !found }
  ' "$dir/bundle/manifest.raucm"
}

# valve_unpack DIR: unpacks the verified squashfs into DIR/bundle and checks
# that it is a SteamOS aarch64 rootfs update.
valve_unpack() {
  local dir=$1
  unsquashfs -q -no-xattrs -d "$dir/bundle" "$dir/bundle.sqfs" > /dev/null \
    || valve_die "cannot unpack bundle"
  [[ $(valve_manifest "$dir" update.compatible) == "steamos-aarch64" ]] \
    || valve_die "bundle is not for steamos-aarch64"
  local index
  index=$(valve_manifest "$dir" image.rootfs.filename) || valve_die "no rootfs image"
  [[ $index == "rootfs.img.caibx" && -f $dir/bundle/$index ]] \
    || valve_die "unexpected rootfs image $index"
}

# valve_extract DIR STORE TARGET: rebuilds the rootfs onto TARGET (a file or a
# partition) and checks its size and SHA-256 against the manifest.
valve_extract() {
  local dir=$1 store=$2 target=$3 size sha observed
  [[ $store =~ $VALVE_HOSTS_RE || ( -n ${VALVE_MIRROR:-} && $store == "${VALVE_MIRROR%/}/"* ) ]] \
    || valve_die "chunk store is neither a Valve host nor the mirror: $store"
  size=$(valve_manifest "$dir" image.rootfs.size) || valve_die "no rootfs size"
  sha=$(valve_manifest "$dir" image.rootfs.sha256) || valve_die "no rootfs sha256"
  [[ $size =~ ^[0-9]+$ && $sha =~ ^[0-9a-f]{64}$ ]] || valve_die "bad rootfs size or digest"
  if [[ -b $target ]]; then
    (( $(blockdev --getsize64 "$target") >= size )) || valve_die "$target is smaller than $size"
  fi
  # In place (-k): writes a partition directly, and a rerun after an
  # interruption fetches only the chunks still missing.
  local extract=("${DESYNC:-desync}" extract -k -n 16 --error-retry 10 -s "${store%/}/"
    "$dir/bundle/rootfs.img.caibx" "$target")
  if [[ -n ${VALVE_PROGRESS_TTY:-} ]]; then
    # desync draws its progress bar only on a terminal: a pseudo-terminal
    # shown on VALVE_PROGRESS_TTY, with its transcript kept for the error.
    if ! script -qefc "$(printf '%q ' "${extract[@]}")" "$dir/desync.log" > "$VALVE_PROGRESS_TTY"; then
      tr '\r' '\n' < "$dir/desync.log" | grep -v -e '^\s*$' -e '^Script \(started\|done\) on ' | tail -n 15 >&2
      valve_die "rebuilding the rootfs failed"
    fi
  else
    "${extract[@]}" || valve_die "rebuilding the rootfs failed"
  fi
  observed=$(head -c "$size" "$target" | sha256sum | cut -d' ' -f1)
  [[ $observed == "$sha" ]] || valve_die "rootfs digest $observed does not match the manifest"
}
