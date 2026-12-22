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

# Whether DEVICE has a key in SLOT: 1 if it has none, 2 if that can't be read.
luks_has_slot() {
  local dump
  dump=$(cryptsetup luksDump "$1") || return 2
  [[ $'\n'$dump$'\n' == *$'\n'"  $2: luks2"$'\n'* ]]
}

# Whether SECRET is the one DEVICE has in SLOT.
# usage: luks_in_slot DEVICE SECRET SLOT
luks_in_slot() {
  printf '%s' "$2" | cryptsetup open --batch-mode --test-passphrase --key-slot "$3" --key-file=- "$1" 2> /dev/null
}

# Whether DEVICE is a container luks_finish finished: its header can be read,
# and it has the recovery key, which comes last. A wrong secret says nothing
# about that. Returns 1 if it is not. Any other status, as for a device that is
# busy or gone, says nothing about the container.
luks_whole() {
  local status=0
  cryptsetup isLuks "$1" 2> /dev/null || status=$?
  (( status == 0 )) || return "$status"
  luks_has_slot "$1" "$LUKS_RECOVERY_SLOT"
}

# What the prompt at each start can't take in a new PASSWORD, as a sentence, or
# nothing. systemd-ask-password loses control characters: before systemd 259
# some of them, since then all, so an update could lock an owner out. Of a
# password over 2047 bytes it hands on nothing. The limit is that of
# cryptsetup's own prompt, for whoever opens the disk with another system.
# It can't see every such key: dialog, at the first boot, uses Tab and the arrow
# keys itself, and neither it nor read hands on Ctrl+Space, which ends systemd's
# prompt. So each question for a new password has PASSWORD_KEYS.
# usage: password_flaw PASSWORD
PASSWORD_KEYS="It can have letters, digits, symbols and spaces, but no keys such as Tab, the arrows or Ctrl."
password_flaw() {
  local LC_ALL=C.UTF-8
  if [[ $1 == *[[:cntrl:]]* ]]; then
    echo "The password has a character from Tab, an arrow key or Ctrl, which would be lost when SteamOS starts."
  elif LC_ALL=C; (( ${#1} > 512 )); then
    echo "The password is too long: it can have 512 bytes."
  fi
}

# Put the saved KEYMAP on CONSOLE with everything it says and nothing from
# before: a file without combinations for its dead keys would leave the ones the
# console had. The password is chosen and asked for with this one command, so
# the same keys type the same characters each time.
# usage: keymap_load CONSOLE KEYMAP
keymap_load() { loadkeys -q --clearcompose -C "$1" "$2"; }

# The characters of TEXT that no key types with KEYMAP, a file or the name of a
# keymap, each once. A character that takes a dead key or Compose counts as one
# of them, and so does one that only a key types which not every keyboard has,
# such as the one beside the left Shift key (86): a keymap says nothing about the
# keyboard. A saved KEYMAP names those of them that this Mac's keyboard has.
# With TABLES only that many of the keymap's tables count: 2 for what a key types
# alone and with Shift.
# Returns 1 if there are any, 2 if loadkeys refuses KEYMAP.
# usage: keymap_lacks KEYMAP TEXT [TABLES]
keymap_lacks() {
  local LC_ALL=C.UTF-8 values value code i=-1 lacks= keys
  local -A types=()
  # The kernel's tables, after a magic word and a flag for each table. A value
  # is a Latin-1 character or letter (types 0 and 11), something that types no
  # character (the other types), or a Unicode character with the top four bits
  # inverted.
  values=$(loadkeys --bkeymap --unicode "$1" 2> /dev/null | tail -c +264 | od -An -v -tu2 -w2) && [[ -n $values ]] || return 2
  keys=" $(echo {2..13} {16..27} {30..41} {43..53} 57) $(sed -n '/^# more keys: /{s///p;q}' "$1" 2> /dev/null) "
  for value in $values; do
    i=$(( i + 1 ))  # each table has 128 keys
    (( i < 128 * ${3:-256} )) || break
    [[ $keys == *" $(( i % 128 )) "* ]] || continue
    case $(( value >> 8 )) in
      0 | 11) types[$(( value & 0xff ))]=1 ;;
      [1-9] | 1[0-5]) ;;
      *) types[$(( value ^ 0xf000 ))]=1 ;;
    esac
  done
  for (( i = 0; i < ${#2}; i++ )); do
    printf -v code %d "'${2:i:1}"
    [[ -z ${types[$code]:-} ]] || continue
    types[$code]=1
    lacks+=${2:i:1}
  done
  [[ -n $lacks ]] || return 0
  printf '%s' "$lacks"
  return 1
}

# The keyboard layout a saved KEYMAP is, for whoever types with it: disk-password
# puts its name in the first line. Nothing if there is none.
keymap_name() {
  local line=
  { read -r line < "$1"; } 2> /dev/null || :
  [[ $line != "# layout: "* ]] || printf '%s' "${line#"# layout: "}"
}

# Move the password OLD authorizes to NEW on every DEVICE. NEW joins OLD
# everywhere before OLD goes anywhere, so whenever it stops, one of the two
# opens every container. Running it again with that one finishes it. So does the
# recovery key, but if that run stops as well, OLD can be left on some and NEW on
# others: the recovery key still opens all of them, and finishes it.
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
