# shellcheck shell=bash
# SPDX-License-Identifier: MIT
# The LUKS2 containers of an encrypted SteamOS: var-A, var-B and home. All
# three open with the owner's disk password and with one recovery key, each in
# a key slot of its own, as on Aurora's other systems. A container is opened as
# luks-<its partition's UUID>, the name the partition set links go by.
LUKS_PASSWORD_SLOT=1
LUKS_RECOVERY_SLOT=2
# Holds the new password while a change is under way.
LUKS_CHANGE_SLOT=3

# A new recovery key: six groups of four, without 0/O and 1/I.
recovery_key() {
  local alphabet=ABCDEFGHJKLMNPQRSTUVWXYZ23456789 byte key=
  for byte in $(od -An -v -tu1 -N24 /dev/urandom); do key+=${alphabet:byte % 32:1}; done
  recovery_form "$key"
}

# What a typed recovery key is in its key slot, however it was typed: in lower
# case, without dashes, with spaces. Fails for anything else.
recovery_form() {
  local key=${1//[- ]/} form='' i
  key=${key^^}
  [[ $key =~ ^[ABCDEFGHJKLMNPQRSTUVWXYZ23456789]{24}$ ]] || return 1
  for i in 0 4 8 12 16 20; do form+=-${key:i:4}; done
  printf '%s' "${form#-}"
}

# shellcheck disable=SC2034  # LUKS_SECRET is for the caller.
# Open DEVICE with SECRET, the password or the recovery key, as mapping NAME;
# without a NAME only check it. LUKS_SECRET is then the secret as its key slot
# has it. Returns cryptsetup's status: 2 for a wrong secret.
# usage: luks_unlock DEVICE SECRET [NAME]
luks_unlock() {
  local device=$1 secret=$2 name=${3:-} form status=0
  local open=(cryptsetup open --batch-mode --key-file=-)
  if [[ -n $name ]]; then open+=("$device" "$name"); else open+=(--test-passphrase "$device"); fi
  LUKS_SECRET=$secret
  printf '%s' "$secret" | "${open[@]}" 2> /dev/null || status=$?
  if (( status == 2 )) && form=$(recovery_form "$secret") && [[ $form != "$secret" ]]; then
    LUKS_SECRET=$form
    status=0
    printf '%s' "$form" | "${open[@]}" 2> /dev/null || status=$?
  fi
  (( status == 0 )) || LUKS_SECRET=
  return "$status"
}

# Make DEVICE a new container. The key files hold the bare secrets. The header
# has room for a Secure Enclave token per user later, as Aurora's others have.
# It is whole only after luks_finish, once it was opened with its options.
# usage: luks_format DEVICE PASSWORD_FILE
#        luks_finish DEVICE PASSWORD_FILE RECOVERY_FILE
luks_format() {
  cryptsetup luksFormat --batch-mode --type luks2 --luks2-metadata-size 256k \
    --key-slot "$LUKS_PASSWORD_SLOT" --key-file "$2" "$1"
}
luks_finish() { cryptsetup luksAddKey --batch-mode --key-file "$2" --key-slot "$LUKS_RECOVERY_SLOT" "$1" "$3"; }

# Whether DEVICE has a key in SLOT.
luks_has_slot() {
  local dump
  dump=$(cryptsetup luksDump "$1") && [[ $'\n'$dump$'\n' == *$'\n'"  $2: luks2"$'\n'* ]]
}

# Whether SECRET is the one DEVICE has in SLOT.
# usage: luks_in_slot DEVICE SECRET SLOT
luks_in_slot() {
  printf '%s' "$2" | cryptsetup open --batch-mode --test-passphrase --key-slot "$3" --key-file=- "$1" 2> /dev/null
}

# Whether DEVICE is a container luks_finish finished: its header can be read,
# and it has the recovery key, which comes last. A wrong secret says nothing
# about that.
luks_whole() { cryptsetup isLuks "$1" 2> /dev/null && luks_has_slot "$1" "$LUKS_RECOVERY_SLOT"; }

# Move the password OLD authorizes to NEW on every DEVICE. Whenever it stops,
# one of the two opens every container: NEW joins OLD everywhere before OLD
# goes anywhere. Running it again with a secret that still works finishes it.
# usage: luks_change_password OLD NEW DEVICE...
luks_change_password() {
  local old=$1 new=$2 device
  shift 2
  for device in "$@"; do
    luks_has_slot "$device" "$LUKS_CHANGE_SLOT" || continue
    # An earlier change stopped here. Its password may be the one given now.
    if luks_in_slot "$device" "$old" "$LUKS_CHANGE_SLOT"; then
      luks_settle_password "$device" "$old" || return
    else
      printf '%s' "$old" | cryptsetup luksKillSlot --batch-mode --key-file=- "$device" "$LUKS_CHANGE_SLOT" || return
    fi
  done
  for device in "$@"; do
    cryptsetup luksAddKey --batch-mode --key-file <(printf '%s' "$old") --key-slot "$LUKS_CHANGE_SLOT" \
      "$device" <(printf '%s' "$new") || return
  done
  for device in "$@"; do luks_settle_password "$device" "$new" || return; done
}

# Make PASSWORD, which the change slot holds, the one in the password slot.
# usage: luks_settle_password DEVICE PASSWORD
luks_settle_password() {
  if luks_has_slot "$1" "$LUKS_PASSWORD_SLOT"; then
    printf '%s' "$2" | cryptsetup luksKillSlot --batch-mode --key-file=- "$1" "$LUKS_PASSWORD_SLOT" || return
  fi
  cryptsetup luksAddKey --batch-mode --key-file <(printf '%s' "$2") --key-slot "$LUKS_PASSWORD_SLOT" \
    "$1" <(printf '%s' "$2") || return
  printf '%s' "$2" | cryptsetup luksKillSlot --batch-mode --key-file=- "$1" "$LUKS_CHANGE_SLOT"
}
