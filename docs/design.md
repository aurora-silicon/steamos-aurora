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
2. It reads `omarchy/install.conf` from the ESP. SteamOS has no disk encryption, so it requires `encrypt=0` and stops otherwise.
3. It finds the ESP from the device tree (`chosen/asahi,efi-system-partition`), Boot and the Root placeholder by the filesystem UUIDs the image recorded, and checks that they are consecutive partitions of one disk. Anything else stops the install.
4. It brings the network up: a wired link at once, otherwise Wi-Fi with iwd, the network chosen on the console. Wi-Fi uses the firmware the initramfs took from the ESP.
5. It downloads Valve's RAUC bundle for the build the image pins (`releases/`), verifies its CMS signature against Valve's CA pinned in this repo, and checks `[update] compatible=steamos-aarch64` and the build.
6. It chooses new partition UUIDs and writes `aurora/replaced-root.json` on the ESP first (Root's UUID and the new UUIDs), then the new layout and Root's extent (`aurora/planned-partitions.json`, removed once the table has it), then replaces `Root` with SteamOS's partitions in the same extent, contiguous, all with the GPT Linux filesystem type: `efi-A` and `efi-B` (256 MiB, FAT), `rootfs-A` and `rootfs-B` (the bundle's image size), `var-A` and `var-B` (2 GiB, ext4), `home` (the rest, ext4 with casefolding as SteamOS formats it). Writing the record first means removal from macOS works at every later step; an interrupted install reruns from `Boot` and resumes from the record.

   The table changes in one write. `sfdisk` edits a copy of it, which must have every other partition as before; then the backup table is written and flushed, then the table that is read, in one write of its entries and header. A power cut leaves `Root` or all of SteamOS's partitions. Only one inside that last write (20 KiB on a Mac) can leave the table unreadable, with the new one whole in the backup. Nothing repairs that by itself: macOS and Linux do not use the backup. A partition tool must write the table again from it (`fdisk` on Linux, `gpt recover` on macOS), and the next start then finishes the install. If `Root` is ever gone with nothing in its place, the next start completes the layout from the plan, provided its space is still free and still starts with the image's placeholder.
7. It rebuilds `rootfs-A` straight onto the partition with desync from Valve's chunk store and checks the SHA-256 and size in the signed manifest. Slot B stays empty until SteamOS's first update writes it. The rebuild is in place: an interrupted install, started again, fetches only the chunks `rootfs-A` doesn't hold yet. After a power cut that is all but the last 30 s or so of the download, which the kernel still held in memory.

The keyboard layout is macOS's: the characters each key types on the Mac, from `keymap=` in `omarchy/install.conf`; else the Linux layout with the same keys as the layout's name in `keyboard=`; else, on the first boot's console, one chosen from a menu. `keyboard-setup` loads it, on the first boot and at each SteamOS boot (`steamos-aurora-keyboard.service`, from the ESP), on the console and for Game Mode, where the Mac's keys are an XKB layout gamescope compiles. Wi-Fi is chosen from a menu. A one-line `aurora/steamos-mirror` on the ESP names an http(s) base URL that serves Valve's paths (a LAN copy, or `tools/valve-mirror`'s cache in `vm-test`); the first boot then downloads from it instead of Valve, with the same signature, chunk and digest checks.

The computer's name and time zone are macOS's too: `hostname=` (the Mac's name on the local network, in lower case) and `timezone=` (a tz database name) in `omarchy/install.conf`. `mac-settings` writes them into SteamOS's `/etc` overlay on `var-A`, where Steam's own settings change them later. Without a name the computer is `steamos`; without a time zone SteamOS has, it keeps the one SteamOS ships with. The installer writes both only for SteamOS, and not for a Reset. Aurora's other first boots skip lines of `install.conf` they don't know.
8. It seeds `var-A` from the root filesystem's own `/var`, with the bundle's index as the seed for the next update, writes the partition sets on both `efi` partitions as `steamos-partsets` does, sets slot A up (below), creates slot A's boot configuration on the ESP with SteamOS's EFI `steamos-bootconf`, installs SteamOS's chainloader (`steamcl.efi`, restricted to this disk) as the ESP's `EFI/BOOT/BOOTAA64.EFI` and reboots into SteamOS. Aurora's GRUB is kept as `aurora/firstboot.efi`.

## Booting SteamOS

m1n1, U-Boot and the ESP are Aurora's, as for every Aurora system. From there it is SteamOS's EFI boot, as on the Steam Deck: `steamcl.efi` picks a slot from the boot configurations in `SteamOS/conf` on the ESP and starts `\EFI\steamos\grubaa64.efi` on that slot's `efi` partition. That GRUB is built by the slot's own `grub-mkimage` and boots the slot's kernel and initramfs from the same partition.

The slot's initramfs is Aurora's systemd initramfs (vendor firmware, early KMS, the Apple storage and display chain), built by the slot's own mkinitcpio, with SteamOS's boot steps as systemd units in place of SteamOS's busybox hooks: name the partitions by partition set from `steamos.efi=PARTUUID=` (as `partsets` does), mount the slot's `var` and the `/etc` overlay on it (as `etc_overlay` does), and merge the Aurora layer into `/usr` (below). The kernel command line is SteamOS's root and partition set plus Aurora's own arguments, from the same GRUB snippets Aurora's other systems use.

The Frame build's boot pieces stay unused: its `steamos-bootconf` keeps A/B state in the Frame's boot firmware, and its `/boot/kernelsetup.sh` writes the Frame's U-Boot. The layer selects SteamOS's EFI `steamos-bootconf`, which the same image ships, and the update hook does not run `kernelsetup.sh`.

### Failed starts

On the Steam Deck, SteamOS's GRUB counts boot attempts with Valve's `steamenv` module, `steamos-boot.service` clears the count once `graphical.target` is reached, and `steamcl` offers the other slot when a slot keeps failing. SteamOS for ARM's GRUB has no such module and `steamcl` only reads the count, so nothing would ever fall back. The slot's own GRUB configuration (`grub-config`) counts instead, in GRUB's environment block on the slot's `efi` partition (`EFI/steamos/grubenv`): each start of the slot adds one before Linux starts, and a drop-in on `steamos-boot.service` clears it where SteamOS marks the slot booted. After three starts in a row without that, the slot's GRUB starts the other slot's GRUB, found by the partition UUID in SteamOS's partition sets and told that it comes from that partition, where it reads its own configuration and count. It keeps doing so until an update writes the slot again or it is chosen in the menu and starts. If the other slot is empty or used up its three starts too, the menu opens instead, with recovery in it. It waits 60 seconds and then starts this slot again; the other slot is not tried again by itself. An update takes away the starts of the slot it writes (`pre-install.sh`, as the last step before the write, so that a refused update leaves them) and gives them back once the slot is complete. So GRUB doesn't fall back to a slot whose update failed or was interrupted. A kernel that GRUB cannot start, because its file is missing or the firmware refuses it, or that has no initramfs, starts the other slot at once under the same conditions. U-Boot does not notice every damaged kernel; one that it starts and that hangs or panics is a failed start like any other. A slot chosen in the menu always gets one more start, whatever its count.

A start that fails must end for that to work by itself: the kernel restarts 30 s after a panic (`panic=30`), and so does the initramfs's emergency mode, which has no shell to wait for (`steamos-aurora-restart.service`). The initramfs hands over to SteamOS only with the layer merged: without it SteamOS would start with no driver for the Mac and with the Frame's services. A Mac that hangs still needs its power button; each such start counts. So does a start the user ends before the desktop or Game Mode is up.

### Recovery

Esc in the second after the slot's GRUB starts opens its menu: this slot, the other slot, and Recovery, which starts `aurora/firstboot.efi`, Aurora's GRUB, and with it Boot's first-boot system. `sudo steamos-aurora-recovery` in SteamOS restarts into it once, for a Mac whose keyboard doesn't work that early. The first-boot system sees that SteamOS is installed (`aurora/steamos-installed` on the ESP, which a finished install writes) and asks before it changes anything: restart into SteamOS, or install SteamOS again, which keeps home. `aurora/recovery/` says nothing about that: it is the Aurora installer's own folder, there before the first install. Installations made before this have no `aurora/steamos-installed`, and their menu doesn't start their installer, which would not ask.

A reinstall downloads and checks everything it can before it changes anything: without a network, with a bundle that fails its signature, or after a power cut, the Mac starts the installed SteamOS as before. Directly before the first write to `rootfs-A`, `install-steamos` puts Aurora's GRUB back in `steamcl`'s place with one rename. From then until the install is complete, starting the Mac resumes it like a first install, and nothing asks. The first-boot system tells the two apart by which of them is in `EFI/BOOT/BOOTAA64.EFI`. `tools/test-reinstall` stops a reinstall at each step and before each command to check this.

Home is only formatted by a first install. Once `aurora/steamos-installed` is on the ESP, `install-steamos` never does, also when it resumes: an ext4 home stays as it is, whatever its label, and anything else, such as a damaged superblock, stops the install before that rename, so SteamOS still starts.

## Updates

SteamOS's updater writes Valve's next root filesystem into the other slot, and RAUC runs a handler before and one after that. With the layer merged both are Aurora's (`layer/files/usr/lib/rauc/`).

`pre-install.sh` gets the Aurora layer for the new SteamOS build, which the bundle's signed manifest names: the running slot's if the build is the same, otherwise Aurora's, downloaded and checked against the layer key. Without a layer it refuses the update there, before RAUC marks the other slot bad and writes it, so the SteamOS in it is still there to go back to. It also refuses while the other slot is mounted, as RAUC would once the slot's starts are gone. An update that waits for its restart is not affected either. The layer stays in `/run` until the update is done.

`post-install.sh` does SteamOS's update steps with SteamOS's own tools (the other slot's partition sets and boot configuration, `holo-sync-var`, `steamos-finalize-install --no-boot-install` in the new slot) and, in place of the bootloader step, runs `slot-setup` for the new slot with that layer. If any step fails, the new slot is not marked to boot and the current slot keeps booting. At the end it gives the new slot three starts to prove itself ([above](#failed-starts)).

At the restart after an update SteamOS copies the old slot's `/var` over the new slot's once more (`holo-post-update-shutdown`), so that what changed since the update isn't lost. The layer must not come along: it belongs to the slot's kernel and SteamOS build, and with the old one the new slot doesn't start. So it is in `/var/boot`, which SteamOS leaves to each slot, and the old slot keeps its own for going back. Everything else the layer keeps in `/var` is the user's or the Mac's, and there the old slot's version is the right one. `tools/test-slot-layers` updates two small slots with different layers, using SteamOS's own scripts, and goes back.

In an update the running slot's `slot-setup` puts the new layer in place, and the new layer's initramfs looks for it there. So the two have to agree on the slot's layout, which has a number (`LAYER_LAYOUT` in `layer.conf`, 2 for `/var/boot`). It is part of the feed's address, `layers/v2/BUILD/`, so installs never see a layer with another one, and it is `layout` in the signed `layer.json`, where `slot-setup` refuses another number or none, whatever the address says. Nothing may ever be published directly under `layers/BUILD/`, where installs from before `/var/boot` look. Without a layer there they refuse the update and keep running; with one, the new slot would not start.

`layer/valve-interfaces` pins the SteamOS scripts this follows; the layer build stops when a release changes one, so each change is reviewed before a layer for that release exists.

## Hardware layer

A systemd system extension (`/var/boot/steamos-aurora/extension` in each slot, see [Updates](#updates)), built per SteamOS build and signed by Aurora (`layer.json`, Ed25519). The initramfs merges it into `/usr` before SteamOS starts, so Aurora's kernel modules, firmware and units are there when systemd and udev start. It holds:

- the same signed packages Aurora's other systems use, from one `[aurora]` snapshot (`AURORA_SNAPSHOT` in `layer/sources`: a signed alarm-aurora release that never changes, so a revision of this repository always gives the same kernel), verified with the pacman keyring, only the paths `layer/packages` lists: `linux-aurora`'s modules, firmware loading, early KMS, user pages;
- Mesa (Aurora's OpenGL driver, Zink and Borealis) from the snapshot's mesa-aurora revision and options (`tools/assemble-layer` stops when the revisions differ, for FEX too), rebuilt inside the SteamOS release with its own toolchain, because `tools/check-layer` shows it needs a newer glibc than SteamOS has, with `layer/patches/mesa/` until those are in mesa-aurora. The other packages run as built;
- gamescope from the commit SteamOS's own gamescope is built from, with `layer/patches/gamescope/` and without OpenVR: its DRM backend otherwise scans out on the GPU's own node, which on a Mac has no display (the display controller is a separate DRM device);
- the SteamOS integration in `layer/files`.

The layer replaces no SteamOS file except those `layer/overrides` lists (Mesa's drivers, gamescope, the update handlers, the EFI `steamos-bootconf`) and `layer/masked`, and every ELF file in it must run on the release. Audio is Aurora's for the headphone jack and microphones: aurora-audio's WirePlumber and microphone configuration, Aurora's UCM profiles, and alsa-lib 1.2.16.1 built against SteamOS, which reads them (UCM syntax 7; SteamOS has 1.2.11). The speakers stay off (`60-steamos-aurora-speakers-off.conf`, no node for any Mac's speaker or sense PCM) until speakerguardd v2 and the PipeWire it needs are in the layer.

## Game Mode on a Mac

SteamOS for ARM is the Steam Frame's build: its Game Mode is a VR session (gamescope's OpenVR backend, Steam's VR gamepad UI) and its services drive the Frame's own hardware. On a Mac the layer:

- masks the Frame's and SteamVR's units and udev rules (`layer/masked`, links to `/dev/null` over SteamOS's files), among them the services that set MAC addresses from the Frame's EEPROM and make every EEPROM world-writable, the hotspot manager for the Frame's headset link, and Valve's factory home partition definition for `systemd-repart`;
- runs Game Mode on the Mac's own screen: drop-ins point `gamescope-session.service` at `steamos-aurora/gamescope-session` (gamescope's DRM backend on the DRM device that has connectors) and `steam.service` at `steamos-aurora/steam` (Steam's gamepad UI without the Frame's and VR modes); gamescope moves the cursor by a touchpad's accelerated motion and offers Steam the resolutions the display controller scales to the built-in panel, which it otherwise treats as a panel with one resolution (`layer/patches/gamescope/`). Steam and gamescope share the file the chosen resolution of each screen is kept in (`GAMESCOPE_MODE_SAVE_FILE`), which the Frame's session doesn't set. x86 Linux games run through Aurora's FEX, built against SteamOS as the system Steam compatibility tool "FEX (Aurora)"; Steam's client runs every x86 runtime through its FEX app (3127680), so `steamos-aurora/steam-fex` makes that app's `fex-compat-tool` in SteamOS's own Steam library start Aurora's `FEXCompatTool`, and puts FEX's Windows DLLs (ARM64EC and WOW64, built from the same tree with llvm-mingw) in place of Valve's in each Proton ARM64 there (at each Steam start, and on each change through `steamos-aurora-steam-fex.path`). It runs with Aurora's x86 Mesa (the native tree's commit, 64- and 32-bit, cross-built against SteamOS's x86 guest image with the headers of `layer/x86-headers`) in place of Valve's in that image. Windows games run on Proton Experimental (ARM64), because Proton 11.0-3 (ARM64)'s Wine crashes on CPUs with SME but no SVE (ValveSoftware/Proton#10441): before Steam starts, `steamos-aurora/steam-compat-default` makes it Steam's default compatibility tool and the user's choice for each game whose tool, as Steam ranks the choices in its appinfo cache (Valve's pin for the game, the game's own tool, Valve's recommendation), is another Windows tool; each choice once, so a tool the user picks later stays.

The keyboard's backlight follows the room's light (`aurora-kbd-light`, as on Aurora's other systems). Game Mode has no desktop to handle keyboard backlight keys, so `steamos-aurora/keyboard-light-keys` binds them through gamescope's action binding protocol: a keyboard's own, and Shift with the screen brightness keys, since a MacBook's built-in keyboard has none. `80-steamos-aurora-backlight.rules` lets SteamOS's user set both backlights, as SteamOS does for the Frame's panel.

`tools/assemble-layer` stops when a release has a unit or udev rule running Frame or VR code (`layer/frame-patterns`) that is neither masked nor reviewed in `layer/kept`, so a new Frame service in a later release is decided on, not run.

## Rules this design keeps

- One kernel tree and one command line for every Mac: Aurora's, from its packages, as on Aurora's other systems.
- Safety values come from the machine: speakers stay muted unless speakerguardd v2 has the machine's limits.
- No Valve software in any Aurora artifact or repository. Valve's public CA certificate is pinned as a trust anchor only.

## Open questions

- Valve's update channel: SteamOS for ARM 0.4.5 updates from the Steam Frame (`vr`) channel. Ask Valve for a generic arm64 build or channel once the proof of concept works, and for a hook in `steamos-finalize-install` for platform boot setup, which would replace the layer's post-install handler.
- Steam itself: x86 games need FEX and the x86 Mesa (`mesa-aurora-fex-guest`) in SteamOS's FEX root.
