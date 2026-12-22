# SteamOS on Aurora: design

Status: proof of concept. Nothing here has run on hardware yet.

## Goal

Valve's SteamOS for ARM on every Apple silicon Mac Aurora supports (M1 to M4, A18 Pro), installed by the Aurora installer, kept up to date by SteamOS's own A/B updater. Aurora never hosts, signs or redistributes Valve software: the Mac downloads it from Valve and checks Valve's signature. Aurora supplies only its own hardware support.

## Pieces

| Piece | What it is | Where it runs |
|---|---|---|
| Installer payload (`steamos-gamemode`, layout `steamos-ab-v1`) | The normal Aurora three-partition payload: ESP boot chain, `Boot` with the first-boot installer, `Root` as an ext4 placeholder | Written by the macOS installer |
| First-boot installer | A small Aurora Linux system that runs from RAM | First boot, and later as SteamOS recovery from `Boot` |
| Hardware layer | Signed Aurora packages (kernel, modules, Mesa, audio, firmware loading, 4K user pages, session) installed into a SteamOS slot | First-boot installer, then SteamOS's update finalizer on every update |

## First boot

1. GRUB on the ESP boots Boot's kernel. Its initramfs copies the first-boot system (`steamos/system.sqfs` on Boot) into RAM and runs it, so nothing it needs lives on `Root`. It is a plain Arch Linux ARM system with Aurora's packages: systemd-networkd, iwd and D-Bus work as on any Aurora system.
2. It reads `omarchy/install.conf` from the ESP. With `encrypt=1` it asks for a disk password before anything else (see [Disk encryption](#disk-encryption)).
3. It finds the ESP from the device tree (`chosen/asahi,efi-system-partition`), Boot and the Root placeholder by the filesystem UUIDs the image recorded, and checks that they are consecutive partitions of one disk. Anything else stops the install.
4. It brings the network up: a wired link at once, otherwise Wi-Fi with iwd: a network macOS saved, if the owner chose that, or one chosen on the console. Wi-Fi uses the firmware the initramfs took from the ESP.
5. It downloads Valve's RAUC bundle for the build the image pins (`releases/`), verifies its CMS signature against Valve's CA pinned in this repo, and checks `[update] compatible=steamos-aarch64` and the build.
6. It chooses new partition UUIDs and writes `aurora/replaced-root.json` on the ESP first (Root's UUID and the new UUIDs), then replaces `Root` with SteamOS's partitions in the same extent, contiguous, all with the GPT Linux filesystem type: `efi-A` and `efi-B` (256 MiB, FAT), `rootfs-A` and `rootfs-B` (the bundle's image size), `var-A` and `var-B` (2 GiB, ext4), `home` (the rest, ext4 with casefolding as SteamOS formats it). Writing the record first means removal from macOS works at every later step; an interrupted install reruns from `Boot` and resumes from the record.
7. It rebuilds `rootfs-A` straight onto the partition with desync from Valve's chunk store and checks the SHA-256 and size in the signed manifest. Slot B stays empty until SteamOS's first update writes it. The rebuild is in place: an interrupted install, started again, fetches only the chunks `rootfs-A` doesn't hold yet. After a power cut that is all but the last 30 s or so of the download, which the kernel still held in memory.

The keyboard layout is macOS's: the characters each key types on the Mac, from `keymap=` in `omarchy/install.conf`; else the Linux layout with the same keys as the layout's name in `keyboard=`; else, on the first boot's console, one chosen from a menu. `keyboard-setup` loads it, on the first boot and at each SteamOS boot (`steamos-aurora-keyboard.service`, from the ESP), on the console and for Game Mode, where the Mac's keys are an XKB layout gamescope compiles. Wi-Fi is chosen from a menu. A one-line `aurora/steamos-mirror` on the ESP names an http(s) base URL that serves Valve's paths (a LAN copy, or `tools/valve-mirror`'s cache in `vm-test`); the first boot then downloads from it instead of Valve, with the same signature, chunk and digest checks.

The computer's name and time zone are macOS's too: `hostname=` (the Mac's name on the local network, in lower case) and `timezone=` (a tz database name) in `omarchy/install.conf`. `mac-settings` writes them into SteamOS's `/etc` overlay on `var-A`, where Steam's own settings change them later. Without a name the computer is `steamos`; without a time zone SteamOS has, it keeps the one SteamOS ships with. The installer writes both only for SteamOS, and not for a Reset. Aurora's other first boots skip lines of `install.conf` they don't know.

macOS's Wi-Fi networks and Bluetooth devices come along only if the owner turned that on in the installer (`macos_wireless=1`). No password or key passes through the installer or the ESP: macOS itself keeps both in the Mac's NVRAM, for its recovery system and its boot picker, and `aurora-wifisync` and `aurora-btsync` read them there, as on Aurora's other systems.

- On the first boot, without a wired link, `macos-wifi` gives iwd those networks, in RAM. If none gets online they are dropped and the menu comes up as usual. The report says how many there were, never which.
- In SteamOS the layer's `aurora-wifisync` and `aurora-btsync` units write NetworkManager and BlueZ's own files at each boot, before either starts, so a network or device added in macOS later comes along too. They run only while `/var/lib/steamos-aurora/macos-wireless` exists, which `install-steamos` writes and an update carries over; deleting it stops them.
8. It seeds `var-A` from the root filesystem's own `/var`, with the bundle's index as the seed for the next update, writes the partition sets on both `efi` partitions as `steamos-partsets` does, sets slot A up (below), creates slot A's boot configuration on the ESP with SteamOS's EFI `steamos-bootconf`, installs SteamOS's chainloader (`steamcl.efi`, restricted to this disk) as the ESP's `EFI/BOOT/BOOTAA64.EFI` and reboots into SteamOS. Aurora's GRUB is kept as `aurora/firstboot.efi`.

## Booting SteamOS

m1n1, U-Boot and the ESP are Aurora's, as for every Aurora system. From there it is SteamOS's EFI boot, as on the Steam Deck: `steamcl.efi` picks a slot from the boot configurations in `SteamOS/conf` on the ESP and starts `\EFI\steamos\grubaa64.efi` on that slot's `efi` partition. That GRUB is built by the slot's own `grub-mkimage` and boots the slot's kernel and initramfs from the same partition.

The slot's initramfs is Aurora's systemd initramfs (vendor firmware, early KMS, the Apple storage and display chain), built by the slot's own mkinitcpio, with SteamOS's boot steps as systemd units in place of SteamOS's busybox hooks: name the partitions by partition set from `steamos.efi=PARTUUID=` (as `partsets` does), mount the slot's `var` and the `/etc` overlay on it (as `etc_overlay` does), and merge the Aurora layer into `/usr` (below). The kernel command line is SteamOS's root and partition set plus Aurora's own arguments, from the same GRUB snippets Aurora's other systems use.

The Frame build's boot pieces stay unused: its `steamos-bootconf` keeps A/B state in the Frame's boot firmware, and its `/boot/kernelsetup.sh` writes the Frame's U-Boot. The layer selects SteamOS's EFI `steamos-bootconf`, which the same image ships, and the update hook does not run `kernelsetup.sh`.

### Failed starts

On the Steam Deck, SteamOS's GRUB counts boot attempts with Valve's `steamenv` module, `steamos-boot.service` clears the count once `graphical.target` is reached, and `steamcl` offers the other slot when a slot keeps failing. SteamOS for ARM's GRUB has no such module and `steamcl` only reads the count, so nothing would ever fall back. The slot's own GRUB configuration (`grub-config`) counts instead, in GRUB's environment block on the slot's `efi` partition (`EFI/steamos/grubenv`): each start of the slot adds one before Linux starts, and a drop-in on `steamos-boot.service` clears it where SteamOS marks the slot booted. After three starts in a row without that, the slot's GRUB starts the other slot's GRUB, found by the partition UUID in SteamOS's partition sets and told that it comes from that partition, where it reads its own configuration and count. It keeps doing so until an update writes the slot again or it is chosen in the menu and starts. If the other slot is empty or used up its three starts too, the menu opens instead, with recovery in it. A kernel that GRUB cannot start, because its file is missing or the firmware refuses it, or that has no initramfs, starts the other slot at once under the same conditions. U-Boot does not notice every damaged kernel; one that it starts and that hangs or panics is a failed start like any other. A slot chosen in the menu always gets one more start, whatever its count.

A start that fails must end for that to work by itself: the kernel restarts 30 s after a panic (`panic=30`), and so does the initramfs's emergency mode, which has no shell to wait for (`steamos-aurora-restart.service`). The initramfs hands over to SteamOS only with the layer merged: without it SteamOS would start with no driver for the Mac and with the Frame's services. A Mac that hangs still needs its power button; each such start counts. So does a start the user ends before the desktop or Game Mode is up.

### Recovery

Esc in the second after the slot's GRUB starts opens its menu: this slot, the other slot, and Recovery, which starts `aurora/firstboot.efi`, Aurora's GRUB, and with it Boot's first-boot system. `sudo steamos-aurora-recovery` in SteamOS restarts into it once, for a Mac whose keyboard doesn't work that early. The first-boot system sees that SteamOS is installed (`aurora/recovery` on the ESP, which a finished install writes) and asks before it changes anything: restart into SteamOS, or install SteamOS again, which keeps home. Installations made before this have no `aurora/recovery`, and their menu doesn't start their installer, which would not ask.

A reinstall downloads and checks everything it can before it changes anything: without a network, with a bundle that fails its signature, or after a power cut, the Mac starts the installed SteamOS as before. Directly before the first write to `rootfs-A`, `install-steamos` puts Aurora's GRUB back in `steamcl`'s place with one rename. From then until the install is complete, starting the Mac resumes it like a first install, and nothing asks. The first-boot system tells the two apart by which of them is in `EFI/BOOT/BOOTAA64.EFI`. `tools/test-reinstall` stops a reinstall at each step and before each command to check this.

Home is only formatted by a first install. Once `aurora/recovery` is on the ESP, `install-steamos` never does, also when it resumes: an ext4 home stays as it is, whatever its label (of an encrypted one, the file system in its container counts), and anything else, such as a damaged superblock, stops the install before that rename, so SteamOS still starts.

## Updates

SteamOS's updater writes Valve's next root filesystem into the other slot, then runs RAUC's post-install handler. With the layer merged that handler is Aurora's (`layer/files/usr/lib/rauc/post-install.sh`): it does SteamOS's update steps with SteamOS's own tools (the other slot's partition sets and boot configuration, `holo-sync-var`, `steamos-finalize-install --no-boot-install` in the new slot) and, in place of the bootloader step, runs `slot-setup` for the new slot with the Aurora layer built for the new SteamOS build: the running slot's if the build is the same, otherwise Aurora's, downloaded and checked against the layer key. If any step fails, the new slot is not marked to boot and the current slot keeps booting. `slot-setup` also gives the new slot three starts to prove itself (below).

At the restart after an update SteamOS copies the old slot's `/var` over the new slot's once more (`holo-post-update-shutdown`), so that what changed since the update isn't lost. The layer must not come along: it belongs to the slot's kernel and SteamOS build, and with the old one the new slot doesn't start. So it is in `/var/boot`, which SteamOS leaves to each slot, and the old slot keeps its own for going back. Everything else the layer keeps in `/var` is the user's or the Mac's, and there the old slot's version is the right one. `tools/test-slot-layers` updates two small slots with different layers, using SteamOS's own scripts, and goes back.

In an update the running slot's `slot-setup` puts the new layer in place, and the new layer's initramfs looks for it there. So the place is part of the feed's address: `layers/v2/BUILD/` has the layers for `/var/boot`, and another place needs another address. Nothing may ever be published directly under `layers/BUILD/`, where installs from before `/var/boot` look. Without a layer there they refuse the update and keep running; with one, the new slot would not start.

`layer/valve-interfaces` pins the SteamOS scripts this follows; the layer build stops when a release changes one, so each change is reviewed before a layer for that release exists.

## Disk encryption

Optional, chosen in the Aurora installer (`encrypt=1`). An install without it has the partitions, initramfs and first boot described above, with no question more.

| Partition | Encrypted | Why |
|---|---|---|
| `home` | yes | games, saves and the Steam login; SteamOS also keeps its logs, caches and core dumps there |
| `var-A`, `var-B` | yes | `/etc`'s changes (accounts, Wi-Fi passwords), Bluetooth keys, `/var` |
| `rootfs-A`, `rootfs-B` | no | Valve's public files, which SteamOS's updater writes as a whole; files a user adds after `steamos-readonly disable` are not protected |
| `efi-A`, `efi-B`, the ESP | no | the kernel, initramfs and boot configuration, which run before the password is typed |

SteamOS's swap is in RAM (zram), so nothing else reaches the disk. This protects a Mac that is off or stolen. It does not detect a changed kernel or initramfs: like Aurora's other systems, SteamOS starts from files that nothing signs.

**Containers.** Each is LUKS2 with cryptsetup's defaults and a 256 KiB header, as on Aurora's other systems, so a later version can add the Secure Enclave without encrypting again. All three open with the owner's disk password (key slot 1) and with one recovery key (slot 2, 24 characters). The GPT partitions keep their names, UUIDs and type: `aurora/replaced-root.json` and removal from macOS are the same for an encrypted SteamOS, and need no password.

**First boot.** `disk-password` asks for the password on the Mac's console and shows the recovery key once, before the network and the download, so the rest needs nobody. macOS, the ESP and the first-boot report never see either; both stay in RAM until the install ends. An install that did not finish starts over with a new password and key. Installing again over a finished SteamOS (`A.conf` or `aurora/recovery` is on the ESP) asks for the password or recovery key it has, and keeps the containers, their keys and `home`. All three must open before the network and the download, and again before Aurora's GRUB takes `steamcl`'s place, so a wrong password leaves the installed SteamOS as it was. A `var` whose container is damaged (no readable header) or was never finished can't open with anything. Its contents are replaced anyway, so `disk-password` also asks for the secret that was not typed, checks both against `home`, and `install-steamos` makes only that container new, with the same password and recovery key. A password that a readable container refuses never counts as damage: it may only be the wrong one. The recovery key does, because no change of password touches it: a `var` it doesn't open, although it opens `home`, has damaged key slots and is made new in the same way. With a damaged `home`, or an encrypted one while `install.conf` says `encrypt=0`, the install stops and `home` is not touched. A reinstall that is interrupted after that asks for the password again, but not whether to install. Without the password and the recovery key, only removing SteamOS in macOS and installing it again helps.

**Each start.** `slot-setup` adds the `steamos-aurora-unlock` hook to a slot whose `var` is encrypted. After the partition sets are named, it asks for the password through systemd's console agent, opens the booted slot's `var`, then `home` and the other slot's `var`, and the start goes on as usual. A wrong password asks again, without a limit or a timeout. After a change of password that stopped partway, one password can open `var` but not `home`. Then a second question asks for the other password or the recovery key; Enter starts SteamOS without `home`, where Game Mode can't run and nothing in `home` changes. The recovery key may be typed in lower case and without dashes. The console types with the keymap the password was chosen with: the first boot saves it in `/var/lib/steamos-aurora/unlock.keymap`, after checking that loading it gives the same keys, and updates carry it over. SteamOS's `loadkeys` is older than the first boot's and refuses a whole file for one name it doesn't know, so `slot-setup` has the slot's own `loadkeys` check the file, and an install or update stops if it is refused. Should it fail to load at a start after all, the prompt says that the keys are those of a US keyboard. Only a built-in or USB keyboard works here, because Bluetooth starts later. A Mac that is switched off at the password has not failed to start: while either prompt waits, the start GRUB counted is taken back, and it counts again before anything else happens (see [Failed starts](#failed-starts)).

**Updates and rollback.** An opened container is named `luks-<partition UUID>`, and the partition set links (`/dev/disk/by-partsets/B/var`) point at it instead of the partition. SteamOS's updater, `steamos-chroot`, `holo-sync-var` and the post-install handler use only those links, so they format, mount and sync the other slot's `var` inside its container, unchanged. If a container is not open its link is missing: the update stops and the current slot stays. The link of an encrypted slot's `var` or `home` never names the partition itself, so a damaged header can't make an update write an unencrypted `var`. Both slots unlock with the same password, so a rollback needs nothing special.

**Changing the password.** `sudo steamos-aurora-disk-password`, with the current password or the recovery key. The new password is added to every container before the old one is removed from any, so one of them opens all three whenever it stops; running it again finishes the change.

## Hardware layer

A systemd system extension (`/var/boot/steamos-aurora/extension` in each slot, see [Updates](#updates)), built per SteamOS build and signed by Aurora (`layer.json`, Ed25519). The initramfs merges it into `/usr` before SteamOS starts, so Aurora's kernel modules, firmware and units are there when systemd and udev start. It holds:

- the same signed packages Aurora's other systems use, from one `[aurora]` snapshot (`AURORA_SNAPSHOT` in `layer/sources`: a signed alarm-aurora release that never changes, so a revision of this repository always gives the same kernel), verified with the pacman keyring, only the paths `layer/packages` lists: `linux-aurora`'s modules, firmware loading, early KMS, user pages;
- Mesa (Aurora's OpenGL driver, Zink and Borealis) from the snapshot's mesa-aurora revision and options (`tools/assemble-layer` stops when the revisions differ, for FEX too), rebuilt inside the SteamOS release with its own toolchain, because `tools/check-layer` shows it needs a newer glibc than SteamOS has, with `layer/patches/mesa/` until those are in mesa-aurora. The other packages run as built;
- gamescope from the commit SteamOS's own gamescope is built from, with `layer/patches/gamescope/` and without OpenVR: its DRM backend otherwise scans out on the GPU's own node, which on a Mac has no display (the display controller is a separate DRM device);
- the SteamOS integration in `layer/files`.

The layer replaces no SteamOS file except those `layer/overrides` lists (Mesa's drivers, gamescope, the post-install handler, the EFI `steamos-bootconf`) and `layer/masked`, and every ELF file in it must run on the release. Audio is Aurora's for the headphone jack and microphones: aurora-audio's WirePlumber and microphone configuration, Aurora's UCM profiles, and alsa-lib 1.2.16.1 built against SteamOS, which reads them (UCM syntax 7; SteamOS has 1.2.11). The speakers stay off (`60-steamos-aurora-speakers-off.conf`, no node for any Mac's speaker or sense PCM) until speakerguardd v2 and the PipeWire it needs are in the layer.

## Game Mode on a Mac

SteamOS for ARM is the Steam Frame's build: its Game Mode is a VR session (gamescope's OpenVR backend, Steam's VR gamepad UI) and its services drive the Frame's own hardware. On a Mac the layer:

- masks the Frame's and SteamVR's units and udev rules (`layer/masked`, links to `/dev/null` over SteamOS's files), among them the services that set MAC addresses from the Frame's EEPROM and make every EEPROM world-writable, the hotspot manager for the Frame's headset link, and Valve's factory home partition definition for `systemd-repart`;
- runs Game Mode on the Mac's own screen: drop-ins point `gamescope-session.service` at `steamos-aurora/gamescope-session` (gamescope's DRM backend on the DRM device that has connectors) and `steam.service` at `steamos-aurora/steam` (Steam's gamepad UI without the Frame's and VR modes); gamescope moves the cursor by a touchpad's accelerated motion (`layer/patches/gamescope/`). x86 Linux games run through Aurora's FEX, built against SteamOS as the system Steam compatibility tool "FEX (Aurora)"; Steam's client runs every x86 runtime through its FEX app (3127680), so `steamos-aurora/steam-fex` makes that app's `fex-compat-tool` in SteamOS's own Steam library start Aurora's `FEXCompatTool`, and puts FEX's Windows DLLs (ARM64EC and WOW64, built from the same tree with llvm-mingw) in place of Valve's in each Proton ARM64 there (at each Steam start, and on each change through `steamos-aurora-steam-fex.path`). It runs with Aurora's x86 Mesa (the native tree's commit, 64- and 32-bit, cross-built against SteamOS's x86 guest image with the headers of `layer/x86-headers`) in place of Valve's in that image. Windows games run on Proton Experimental (ARM64), because Proton 11.0-3 (ARM64)'s Wine crashes on CPUs with SME but no SVE (ValveSoftware/Proton#10441): before Steam starts, `steamos-aurora/steam-compat-default` makes it Steam's default compatibility tool and the user's choice for each game whose tool, as Steam ranks the choices in its appinfo cache (Valve's pin for the game, the game's own tool, Valve's recommendation), is another Windows tool; each choice once, so a tool the user picks later stays.

`tools/assemble-layer` stops when a release has a unit or udev rule running Frame or VR code (`layer/frame-patterns`) that is neither masked nor reviewed in `layer/kept`, so a new Frame service in a later release is decided on, not run.

## Rules this design keeps

- One kernel tree and one command line for every Mac: Aurora's, from its packages, as on Aurora's other systems.
- Safety values come from the machine: speakers stay muted unless speakerguardd v2 has the machine's limits.
- No Valve software in any Aurora artifact or repository. Valve's public CA certificate is pinned as a trust anchor only.

## Open questions

- Valve's update channel: SteamOS for ARM 0.4.5 updates from the Steam Frame (`vr`) channel. Ask Valve for a generic arm64 build or channel once the proof of concept works, and for a hook in `steamos-finalize-install` for platform boot setup, which would replace the layer's post-install handler.
- Disk encryption: unlocking with the Secure Enclave, as Aurora's other systems do, is not there yet. A Mac with only a Bluetooth keyboard can't type the password.
- Steam itself: x86 games need FEX and the x86 Mesa (`mesa-aurora-fex-guest`) in SteamOS's FEX root.
