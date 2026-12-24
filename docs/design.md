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
6. It chooses new partition UUIDs and writes `aurora/replaced-root.json` on the ESP first (Root's UUID and the new UUIDs), then replaces `Root` with SteamOS's partitions in the same extent, contiguous, all with the GPT Linux filesystem type: `efi-A` and `efi-B` (256 MiB, FAT), `rootfs-A` and `rootfs-B` (the bundle's image size), `var-A` and `var-B` (2 GiB, ext4), `home` (the rest, ext4 with casefolding as SteamOS formats it). Writing the record first means removal from macOS works at every later step; an interrupted install reruns from `Boot` and resumes from the record.
7. It rebuilds `rootfs-A` straight onto the partition with desync from Valve's chunk store and checks the SHA-256 and size in the signed manifest. Slot B stays empty until SteamOS's first update writes it. The rebuild is in place: an interrupted install, started again, fetches only the chunks `rootfs-A` doesn't hold yet. After a power cut that is all but the last 30 s or so of the download, which the kernel still held in memory.

The keyboard layout is macOS's: the characters each key types on the Mac, from `keymap=` in `omarchy/install.conf`; else the Linux layout with the same keys as the layout's name in `keyboard=`; else, on the first boot's console, one chosen from a menu. `keyboard-setup` loads it, on the first boot and at each SteamOS boot (`steamos-aurora-keyboard.service`, from the ESP), on the console and for Game Mode, where the Mac's keys are an XKB layout gamescope compiles. Wi-Fi is chosen from a menu. A one-line `aurora/steamos-mirror` on the ESP names an http(s) base URL that serves Valve's paths (a LAN copy, or `tools/valve-mirror`'s cache in `vm-test`); the first boot then downloads from it instead of Valve, with the same signature, chunk and digest checks.
8. It seeds `var-A` from the root filesystem's own `/var`, with the bundle's index as the seed for the next update, writes the partition sets on both `efi` partitions as `steamos-partsets` does, sets slot A up (below), creates slot A's boot configuration on the ESP with SteamOS's EFI `steamos-bootconf`, installs SteamOS's chainloader (`steamcl.efi`, restricted to this disk) as the ESP's `EFI/BOOT/BOOTAA64.EFI` and reboots into SteamOS. Aurora's GRUB is kept as `aurora/firstboot.efi`.

## Booting SteamOS

m1n1, U-Boot and the ESP are Aurora's, as for every Aurora system. From there it is SteamOS's EFI boot, as on the Steam Deck: `steamcl.efi` picks a slot from the boot configurations in `SteamOS/conf` on the ESP and starts `\EFI\steamos\grubaa64.efi` on that slot's `efi` partition. That GRUB is built by the slot's own `grub-mkimage` and boots the slot's kernel and initramfs from the same partition.

The slot's initramfs is Aurora's systemd initramfs (vendor firmware, early KMS, the Apple storage and display chain), built by the slot's own mkinitcpio, with SteamOS's boot steps as systemd units in place of SteamOS's busybox hooks: name the partitions by partition set from `steamos.efi=PARTUUID=` (as `partsets` does), mount the slot's `var` and the `/etc` overlay on it (as `etc_overlay` does), and merge the Aurora layer into `/usr` (below). The kernel command line is SteamOS's root and partition set plus Aurora's own arguments, from the same GRUB snippets Aurora's other systems use.

A Mac's own kernel arguments go into `aurora/steamos-cmdline` on the ESP, which macOS can write before the first boot, like `aurora/steamos-mirror`: one line of letters, digits, spaces and `. _ = : , / @ -`. `slot-setup` puts them after Aurora's in every slot it sets up, at the first boot and at each update. An update is the work of the layer that is running: one from before this file ignores it, and the new slot starts without the arguments. If the file cannot be read or is not such a line, the installation or the update stops and says why: a Mac may need these arguments to stay silent. A slot that is set up keeps its arguments. To take them out, remove the file, and delete them from the `linux` line in `/efi/EFI/steamos/grub.cfg` as well.

The Frame build's boot pieces stay unused: its `steamos-bootconf` keeps A/B state in the Frame's boot firmware, and its `/boot/kernelsetup.sh` writes the Frame's U-Boot. The layer selects SteamOS's EFI `steamos-bootconf`, which the same image ships, and the update hook does not run `kernelsetup.sh`.

## Updates

SteamOS's updater writes Valve's next root filesystem into the other slot, then runs RAUC's post-install handler. With the layer merged that handler is Aurora's (`layer/files/usr/lib/rauc/post-install.sh`): it does SteamOS's update steps with SteamOS's own tools (the other slot's partition sets and boot configuration, `holo-sync-var`, `steamos-finalize-install --no-boot-install` in the new slot) and, in place of the bootloader step, runs `slot-setup` for the new slot with the Aurora layer built for the new SteamOS build: the one the slot already has if the build is the same, otherwise Aurora's, downloaded and checked against the layer key. If any step fails, the new slot is not marked to boot and the current slot keeps booting. Valve's boot counting and rollback stay as they are.

`layer/valve-interfaces` pins the SteamOS scripts this follows; the layer build stops when a release changes one, so each change is reviewed before a layer for that release exists.

## Hardware layer

A systemd system extension (`/var/lib/extensions/steamos-aurora` in each slot's `var`), built per SteamOS build and signed by Aurora (`layer.json`, Ed25519). The initramfs merges it into `/usr` before SteamOS starts, so Aurora's kernel modules, firmware and units are there when systemd and udev start. It holds:

- the same signed packages Aurora's other systems use, from one `[aurora]` snapshot (`AURORA_SNAPSHOT` in `layer/sources`: a signed alarm-aurora release that never changes, so a revision of this repository always gives the same kernel), verified with the pacman keyring, only the paths `layer/packages` lists: `linux-aurora`'s modules, firmware loading, early KMS, user pages;
- Mesa (Aurora's OpenGL driver, Zink and Borealis) from the snapshot's mesa-aurora revision and options (`tools/assemble-layer` stops when the revisions differ, for FEX too), rebuilt inside the SteamOS release with its own toolchain, because `tools/check-layer` shows it needs a newer glibc than SteamOS has, with `layer/patches/mesa/` and `layer/patches/fex/` until those are in mesa-aurora and Aurora's FEX. The other packages run as built;
- gamescope from the commit SteamOS's own gamescope is built from, with `layer/patches/gamescope/` and without OpenVR: its DRM backend otherwise scans out on the GPU's own node, which on a Mac has no display (the display controller is a separate DRM device);
- the SteamOS integration in `layer/files`.

The layer replaces no SteamOS file except those `layer/overrides` lists (Mesa's drivers, gamescope, PipeWire, the post-install handler, the EFI `steamos-bootconf`) and `layer/masked`, and every ELF file in it must run on the release. Audio is Aurora's for the headphone jack and microphones: aurora-audio's WirePlumber and microphone configuration, Aurora's UCM profiles, and alsa-lib 1.2.16.1 built against SteamOS, which reads them (UCM syntax 7; SteamOS has 1.2.11).

### Built-in speakers

Wrong limits can damage a Mac's speakers. They exist for SteamOS only behind speakerguardd v2, the speaker protection of Aurora's other systems, and only with this Mac's own limits:

- **No other path.** `60-steamos-aurora-speakers-off.conf` keeps WirePlumber from creating a node for any Mac's speaker or sense PCM. The UCM profiles don't name the speakers' PCM either (`SpeakerPCM.conf`): with a name, PipeWire opens it at every start to try it. speakerguardd's nodes come from a PipeWire graph made for this boot in `/run/speakerguardd-graph`, after its silent self-check has passed for this Mac, kernel and tuning. The PCM itself is not closed by this: PipeWire opens it for some milliseconds each time it starts with that graph (seen with a virtual card). A Mac that must stay silent therefore needs the udev rule in [speaker-test.md](speaker-test.md#1-without-speakerguardd).
- **This Mac's limits.** `aurora-speaker-upgrade.service` reads the Mac's speaker tuning from Apple's restore image, about 26 MB of it, at the first boot with a network and keeps it in `/var/lib/aurora-speaker-upgrade`. It turns the speakers on by itself only where protected playback on that speaker is on record. On other Macs `sudo aurora-speaker-upgrade` does, if the self-check passes.
- **No protection, no speakers.** `steamos-aurora-speakers-off.service` looks after every start of `speakerguardd-v2.service`, also one that a condition or a failed dependency ended before it began, and at every end of it: a crash, a clean exit, `systemctl stop`, a restart for another user that speakerguardd's own check refuses. `steamos-aurora-speakers-end.service` sees the end also when the supervisor's unit was masked or changed while it ran. It also looks each time the speakers were linked or dropped, and when an upgrade ends, also one started by hand and killed (`steamos-aurora-speakers-off.path`). The speakers stay only if systemd reports the supervisor as running. An upgrade that has yet to start it gets five minutes. The speakers go when the supervisor was stopped or refused, has failed for good, has crashed five times in two minutes, is still not ready after two minutes, or when systemd gives no answer, and also when the service itself is killed or runs out of time. It first blocks and stops everything that links the speakers, the self-check of an interrupted start included, then removes them and watches for five seconds that they stay away. If they come back, or any of this cannot be done or seen, it deletes the graph's files, kills PipeWire, which starts again without speakers, and is left as failed. Then nothing links them before the next start of the Mac.
- **What PipeWire may still have counts**, not which files are there. When provisioning or the self-check fails, speakerguardd deletes the graph's files and does not restart PipeWire, which keeps the speakers. So speakerguardd's units set `/run/steamos-aurora-speakers-linked` before they link the speakers, and do not link them if that fails. Only a removal that went through takes the mark away.
- **Asleep.** Only for a sleep, and at the shutdown, may the supervisor end and the speakers stay listed: speakerguardd unlinks them, stops the supervisor itself and starts it again after the sleep. That start is looked at like every other, and so is a sleep that ends without one. Whenever speakerguardd does not hold the speakers, the kernel keeps them at its own limit.
- **Updates.** SteamOS's updater carries `/var` to the other slot, but only listed files of `/etc`. `/etc/atomic-update.conf.d/steamos-aurora.conf` lists speakerguardd's. The self-check runs again on the new kernel.

The speaker graph needs Aurora's PipeWire, so its library, modules and graph plugins (1.6.12) replace SteamOS's (1.6.8). SteamOS's PipeWire programs, settings, Bluetooth codecs and JACK stay.

To keep the speakers off, stop both services with `sudo systemctl stop speakerguardd-v2.service aurora-speaker-upgrade.service`, then mask them with `sudo systemctl mask` and the same two names, then restart the Mac. A mask alone does not stop a service that runs, and `systemctl disable` changes nothing: the layer's own links start them.

`tools/test-speaker-guard` and `tools/test-speaker-rule` check all of this without a Mac. [speaker-test.md](speaker-test.md) is the test on a Mac without a sound; muting the speakers is not enough for that.

## Game Mode on a Mac

SteamOS for ARM is the Steam Frame's build: its Game Mode is a VR session (gamescope's OpenVR backend, Steam's VR gamepad UI) and its services drive the Frame's own hardware. On a Mac the layer:

- masks the Frame's and SteamVR's units and udev rules (`layer/masked`, links to `/dev/null` over SteamOS's files), among them the services that set MAC addresses from the Frame's EEPROM and make every EEPROM world-writable, the hotspot manager for the Frame's headset link, and Valve's factory home partition definition for `systemd-repart`;
- runs Game Mode on the Mac's own screen: drop-ins point `gamescope-session.service` at `steamos-aurora/gamescope-session` (gamescope's DRM backend on the DRM device that has connectors) and `steam.service` at `steamos-aurora/steam` (Steam's gamepad UI without the Frame's and VR modes); gamescope moves the cursor by a touchpad's accelerated motion (`layer/patches/gamescope/`). x86 Linux games run through Aurora's FEX, built against SteamOS as the system Steam compatibility tool "FEX (Aurora)"; Steam's client runs every x86 runtime through its FEX app (3127680), so `steamos-aurora/steam-fex` makes that app's `fex-compat-tool` in SteamOS's own Steam library start Aurora's `FEXCompatTool`, and puts FEX's Windows DLLs (ARM64EC and WOW64, built from the same tree with llvm-mingw) in place of Valve's in each Proton ARM64 there (at each Steam start, and on each change through `steamos-aurora-steam-fex.path`). It runs with Aurora's x86 Mesa (the native tree's commit, 64- and 32-bit, cross-built against SteamOS's x86 guest image with the headers of `layer/x86-headers`) in place of Valve's in that image. Windows games run on Proton Experimental (ARM64), because Proton 11.0-3 (ARM64)'s Wine crashes on CPUs with SME but no SVE (ValveSoftware/Proton#10441): before Steam starts, `steamos-aurora/steam-compat-default` makes it Steam's default compatibility tool and the user's choice for each game whose tool, as Steam ranks the choices in its appinfo cache (Valve's pin for the game, the game's own tool, Valve's recommendation), is another Windows tool; each choice once, so a tool the user picks later stays.

`tools/assemble-layer` stops when a release has a unit or udev rule running Frame or VR code (`layer/frame-patterns`) that is neither masked nor reviewed in `layer/kept`, so a new Frame service in a later release is decided on, not run. It also stops when a unit that is meant to start has no link in the layer: nothing enables units on the Mac. Meant to start is what a unit's `[Install]` section says, or a link in the package it comes from.

Steam has its own switch for Bluetooth, off by default, and sets the adapter to it at each start, also on the sign-in page. Only its setup of a new Steam Deck or Frame turns the switch on, to pair a controller, and Steam doesn't show that setup on a Mac. So before Steam starts, `steamos-aurora/steam-bluetooth-default` adds `System/Bluetooth/Enabled` to Steam's `config.vdf`, if Steam has no such setting. One the user made, on or off, stays. The sign-in page has no way to pair a keyboard, so there it has to be paired already.

## Rules this design keeps

- One kernel tree and one command line for every Mac: Aurora's, from its packages, as on Aurora's other systems.
- Safety values come from the machine: there are no speakers unless speakerguardd v2 runs with the machine's own limits.
- No Valve software in any Aurora artifact or repository. Valve's public CA certificate is pinned as a trust anchor only.

## Open questions

- Valve's update channel: SteamOS for ARM 0.4.5 updates from the Steam Frame (`vr`) channel. Ask Valve for a generic arm64 build or channel once the proof of concept works, and for a hook in `steamos-finalize-install` for platform boot setup, which would replace the layer's post-install handler.
- Boot counting: the Steam Deck's GRUB counts boot attempts with Valve's steamenv module; the Frame build's GRUB has no such module, so a slot that fails before SteamOS marks it booted is not yet rolled back on its own.
- Recovery: steamcl does not offer Boot's first-boot system once SteamOS is installed.
- Steam itself: x86 games need FEX and the x86 Mesa (`mesa-aurora-fex-guest`) in SteamOS's FEX root.
