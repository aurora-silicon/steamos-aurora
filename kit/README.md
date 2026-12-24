# Hardware test kit

One kernel and one initramfs that test a SteamOS payload on a real Mac entirely from RAM: the installer's first boot onto a RAM disk laid out as a Mac's, then the installed SteamOS with Game Mode on the screen, an update into the other slot, and the way back. The Mac's own disk is never opened. When the test ends, or anything hangs, the Mac restarts as it would have without the kit: into its own system, or into whatever its boot loader waits for.

It checks what CI cannot: Aurora's kernel and drivers with this layer, Game Mode on the screen, the GPU, and PipeWire's outputs. CI runs the kit through all of its steps on a machine that is no Mac ([tests/kit-boot](../tests/kit-boot)), and the same steps with power cuts on a loop disk ([tests/lifecycle](../tests/lifecycle)).

## What keeps the Mac's own system safe

The kit never starts the internal SSD, and never reads or writes data on it.

- [load](load) changes the Mac's device tree before it sends it ([ssd_out.py](ssd_out.py)). As it is in the kit, nearly every one tells aura to prepare the Secure Enclave for Linux, and for that aura starts the SSD and reads from it. `load` takes that out (`aurora,sep-handoff-version`) and switches the SSD off for Linux. It looks at the changed tree again before it sends it, and in the Mac's memory before aura gets it. No option turns that off.
- On a Mac with an M4 or newer, aura switches on the power of PCIe, and with it that of the SSD's part. No loader can turn that off. That does not start the SSD. The aura before the kit's must have switched the SSD's controller off, and `load` asks the power manager: with a running one, the kit's aura may fail. A controller that is off doesn't answer when aura reads which memory it may use (its SART registers). aura 1.0.0b23.1 fails then too, and the Mac restarts, so `load` keeps those registers out of its sight.
- Linux switches off the power of what nothing uses. `load` marks the domains that the SSD's nodes used (`apple,always-on`), so that they stay as with the SSD in use: PCIe shares parts with them.
- The kernel refuses the drivers of internal storage for as long as it runs: `module_blacklist=nvme_apple,mmc_block,spi_nor,phram` and `initcall_blacklist=nvme_init` ([cmdline](cmdline)). `spi_nor` is the chip that holds the Mac's boot settings. `phram` is no storage: it shows aura's logs, which are in memory, as devices of that chip's kind (`mtd`), and the kit tolerates none of these. None of these drivers is in the kit's initramfs either.
- [storage-guard](storage-guard) is the first thing the kit runs, before any driver loads. It stops unless those arguments are in force, none of the drivers is in the kernel, and every disk is a RAM disk, a loop device or on USB. It runs again before each start, and in the installed SteamOS.
- A udev rule restarts the Mac at once if such a disk appears all the same.
- The test disk is never searched for: it is the RAM disk the kit made, or the one USB drive whose serial number you give. A USB drive that holds anything is refused.
- The kit changes nothing about how the Mac starts: no boot policy, no Stage 1, no EFI system partition.
- The watchdog runs from the kit's first program on. A hang after that restarts the Mac within about a minute, a kernel panic after 10 seconds, and a start that takes longer than 90 minutes is ended.

## What keeps it silent

- The kernel refuses the drivers of the Mac's own sound card and of USB sound, like those of internal storage. HDMI and DisplayPort sound is part of the screen's driver and cannot be refused, so such a card can appear, at any time.
- Whatever card appears, only root can open its devices, and PipeWire ignores it ([72-aurora-kit-silent.rules](run/udev/rules.d/72-aurora-kit-silent.rules)). Steam, games and everything else in the session run as SteamOS's user and have no sound output. Nothing of SteamOS that runs as root is known to play sound, but nothing stops root from it.
- Before each start of Game Mode, [sound-gate](sound-gate) looks whether that holds. If the user can open any sound device, or PipeWire may use a card, Game Mode does not start and the test ends.
- The checks fail if PipeWire has a sound device, the user can open one, or anything plays, after Steam started and again after the games.
- Every kit masks the units that turn a Mac's speakers on (`speakerguardd-v2`, `aurora-speaker-upgrade`), should the layer have them. Only the check of the speakers, which no kit runs for now, starts them.
- **There is no kit with `--audio` for now**, one with the Mac's own sound card: `kit/build-kit` refuses to build it, `kit/load` to load it, and its first program to start it. No option lifts that. Its checks, [sound](sound) and [speakers](speakers), start PipeWire with the card open and count "0 and muted" as protection. For a Mac's own speakers it is none: aurora-audio's `aurora-speaker-default.lua` sets them to 50 % and unmutes them when they appear with no volume stored, or 0 (`docs/speaker-test.md`, which comes with the layer's speakers). The refusal goes when both checks close the speakers' devices before PipeWire starts and count no volume as protection.

[tests/kit-silence](../tests/kit-silence) shows this with virtual cards that appear at the wrong moments, and with a card the user can open. It also runs what a kit with `--audio` would, which it puts together itself, in a virtual machine without a sound card of its own. [tests/test-speakers](../tests/test-speakers) runs the check of the speakers against stand-ins. No Mac's card or speakers have been tried.

## Which Mac

| Memory | What runs |
| --- | --- |
| 24 GB or more | everything |
| 16 or 18 GB | the install, then SteamOS in slot A; the update needs a USB drive |
| 8 GB | only with a USB drive |

The RAM disk is compressed and may take at most 60% of the memory. SteamOS's root filesystem takes about 3.9 GiB of it for each slot, Boot and the layer about 1 GiB. The whole test, with both slots and three updates, took 11.2 GiB at most, so it needs a Mac with 24 GB; the first two steps took 4.8. Where the update is left out, the summary says so. With `kit.disk=usb:SERIAL` the test disk is that USB drive, which must be empty and at least 48 GB; all of the test then runs on any Mac. A second start of the kit goes on with an installation that was interrupted. If SteamOS is already installed on the drive, step 1 fails: erase the drive first.

The Mac needs:

- A screen. A Mac without one of its own needs one connected before the start; without it there is no Game Mode to check.
- A wired network with DHCP for the 4.5 GB from Valve: the Mac's Ethernet, or a USB adapter with a Realtek, ASIX or Aquantia chip or one that speaks CDC. On a MacBook that takes a second USB-C port, next to the one with the cable that starts the kit. On a desktop Mac, use a Thunderbolt port for it, and for a USB drive too: the other ports of some of them need firmware from the Mac's own disk, which the kit does not have. A Thunderbolt cable to another Mac or PC does too, if that one gives out addresses by DHCP and leads to the internet; no Mac has tried that with the kit yet.
- Wi-Fi may do instead, though not with `kit.report=`, but someone has to choose the network at the Mac (type the password as on a Belgian keyboard, the layout this test sets), and it needs the Mac's own Wi-Fi firmware, which is normally on its disk; see below. It has not been tried, least of all with the N1 chip of the newest Macs.

## Starting it

Download the `kit` artifact of a [Build run](../.github/workflows/build.yml), or build it with `kit/build-kit`, and unpack it on another computer. An artifact loses the programs' permissions: `chmod +x load receive-report hold-stage1`. It has the kernel, the initramfs, the kernel's arguments (`cmdline`), every Mac's device tree (`dtbs/`), the aura that starts them (`aura.bin`), and `load` with `ssd_out.py`, which does that over USB on a Mac whose m1n1 or aura waits for its proxy.

Get the proxy client of the version `aura.bin` has (`grep -ao '##aura_ver##[^[:cntrl:]]*' aura.bin`), here 1.0.0b23.2. Then start `aura.bin` in the place of what waits on the Mac, whatever its version. It lives in RAM and waits for its proxy in turn:

```
git clone -b v1.0.0b23.2 https://github.com/aurora-silicon/aura
export AURADEVICE=/dev/ttyACM0
aura/proxyclient/tools/chainload.py --vector-only -r aura.bin
```

Once the serial device is back, start the kit:

```
./load aura/proxyclient . t6030-j514s.dtb kit.report=http://ADDRESS:8099
```

`load` refuses to start on any other aura: an older one may hand the kernel over in a way it does not know, and newer ones leave starting Linux to the second stage. It checks the kit against its `SHA256SUMS` and hands it to the proxy client's own `tools/linux.py`, with more memory for the initramfs than that takes by default. After `--` it passes `--tty=DEVICE` on to `tools/linux.py`, and refuses its other options, which could replace the kit's arguments. Use no other loader: the device tree has to be changed first, as above, and without all of `cmdline` the kit stops.

[tests/kit-load](../tests/kit-load) does the same with this client and a kit you name, without a Mac: it only keeps a list of what `load` would write where, and checks it. Try that before you take a new kit to a Mac.

Do both without a break. An aura that waits with no computer talking to it restarts the Mac after 178 seconds, and that goes for this one too, until `load` talks to it.

An aura installed as Stage 1 looks for its next stage on the internal SSD, so its own log, which `chainload.py` prints, has lines that start with `nvme:`. `nvme: ANS powered off` must come before `Running proxy...`. If any such line comes later, or anywhere while `load` runs, stop.

Start nothing else in the proxy first, least of all the internal SSD's controller: the kit needs none of it. A Mac with an M4, an A18 Pro or anything newer needs aura as the installer enrolls it, which leaves room for a kernel where those chips let every CPU run code ([aura's notes](https://github.com/aurora-silicon/aura/blob/main/docs/macho-boot-object.md#running-the-os)). Without that room aura refuses to start the kit and says so.

These may follow the device tree:

| Argument | Meaning |
| --- | --- |
| `kit.report=http://ADDRESS:PORT` | send the report there after each step and at the end, and do not wait for a person; [see below](#with-nobody-at-the-mac). ADDRESS is an IP address, not a name: at the end nothing looks names up |
| `kit.disk=usb:SERIAL` | use this USB drive instead of RAM. SERIAL is the USB device's: the first line of `udevadm info -a /dev/sdX \| grep 'ATTRS{serial}'`. `lsblk` may show another one, that of the SSD inside |
| `kit.mirror=http://ADDRESS:PORT` | get SteamOS from a `tools/valve-mirror` on the network; its signature is checked all the same |
| `kit.stages=install` | end after the first checks in slot A |
| `kit.stages=all` | update into slot B as well, whatever the memory |
| `kit.hold=MINUTES` | after the first checks, leave Game Mode to a person for so long |
| `kit.sleep=s2idle` or `deep` | with `kit.hold`: sleep once in this way, until someone wakes the Mac |
| `kit.windows=1` | after the first checks, download a Proton for ARM and run Windows programs in it; [see below](#windows-programs) |
| `kit.wait=SECONDS` | how long the summary stays on the screen (600) |

No partition, boot entry or file on the Mac is needed, and none may be made for it.

For Wi-Fi and Bluetooth, and a MacBook's trackpad, append the firmware the Aurora installer collected (`vendorfw/firmware.cpio` on the Mac's EFI system partition) to the initramfs:

```
mkdir kit && cp firmware.cpio kit/ && echo kit/firmware.cpio | cpio -o -H newc -R 0:0 >> initramfs.img
```

`load` refuses an `initramfs.img` that was changed in any other way.

With it, the checks fail unless Wi-Fi finds a network and Bluetooth is on: Steam turns it off as it comes up, unless its own switch is on, as the layer sets it. They join no network, and the report has only how many there are, not their names. Without the firmware the step still passes, but its line says `not tried: Wi-Fi and Bluetooth`, and the end result says so too. A MacBook's own keyboard must be there in any case. That its keys and the trackpad do something shows only when a person uses them while `kit.hold` runs: the kit counts what they send, and does not keep what it was.

## What you see

1. `Aurora kit VERSION, kernel ...` and `storage-guard: no internal storage can be reached`. If it says `AURORA KIT: STOPPED` instead, it tells why, has done nothing, and restarts the Mac after [one to four minutes](#with-nobody-at-the-mac).
2. The SteamOS installer's first boot, as on any Mac: its checks, then the download with a progress bar.
3. SteamOS starts: Game Mode's welcome screen. The checks run behind it for about four minutes; do not touch the Mac. On a Mac [without a screen](#without-a-screen) there is no Game Mode.
4. With enough memory: the update (Game Mode stays on the screen), a restart into slot B, the same checks and three updates that must be refused, and a restart back into slot A. There another update is cut off while it writes slot B. Slot A must start again by itself, and the next update is cut off at its very end, when slot B is complete but for its three starts. Slot A starts again, an update runs to its end, and slot B starts from it with the same checks. There one more update is refused because slot A is mounted, and then, in the same start, goes through without that.
5. A text screen with one line per step and `RESULT: PASS`, `RESULT: FAIL` with every step that failed, such as `FAIL (2. A: checks, 5. A: checks-and-cut)`, or `RESULT: STOPPED` with the reason. After ten minutes the Mac restarts. Holding the power button at any time turns it off; the kit is gone then.

When checks fail, the step gets to its end and the test goes on with the next one: one thing that does not work must not cost all the others. The test ends early only

- when the storage guard refuses, or anything could play a sound;
- when the kernel reports a bug, an oops or a GPU fault (in the words of the GPU's drivers, [gpu-faults](gpu-faults)), or its messages can't be read;
- when a step left no result, because it hung, was ended after 90 minutes or did not start;
- when the installation or an update failed, an update was not refused as it must be, or the disk does not start the slot the next step expects.

It takes about an hour with everything, nearly half of that for the download; 25 minutes without the update. These are estimates until the first run on a Mac.

## The report

It lives in RAM, so take it off before the Mac restarts, one of these ways:

- `kit/receive-report DIRECTORY ADDRESS 8099` on a computer in the same network, and `kit.report=http://ADDRESS:8099` for the kit. Each step sends the whole report so far, and the last archive, `N-summary`, has all of it.
- A USB drive with a FAT or ext4 file system labelled `KITREPORT`: the kit writes an archive to it at the end. It may be plugged in as late as that, while the summary is on the screen.
- A photo of the summary, if nothing else worked.

It holds serial numbers, IP addresses, the name of a Wi-Fi network if somebody chose one, and the account's name if someone signed in to Steam. Hardware addresses are taken out. Do not post it in public.

`summary.txt` has the results. Each step has a directory with `result`, the journal of that start, the kernel's messages (`dmesg.txt`, in `kernel-faults.txt` those that end the test, and in `gpu-words.txt` those of the GPU's drivers with words such as "fault", which a healthy start has too) and what its checks collected: `A/checks.txt` (the layer, FEX, Steam's client), `graphics.txt`, `sound.txt` (`sound-card.txt` and `speakers.txt` too with `--audio`), `sound-gate.txt` (every sound card with what udev knows about it), `screen.png`, `rauc.txt`, `starts.txt`, and `failed-units.txt`. A step fails if any unit of the system or the session did, except those in [failed-units](failed-units), each for the reason given there. `disk.json` and `disk-before.json` are the partition tables.

`partsets.txt` lists, for every start of SteamOS, each link in `/dev/disk/by-partsets` that the slot's initramfs should have made, and what `steamos-partsets.service` logged. A step fails if one is missing. Without the link to its root file system the start ends in the initramfs, after a minute and a half: the summary then says "the system stopped in emergency mode" and names the links. udev can drop the message that tells it of new rules; `steamos-partsets` then repeats it and logs `try N`, and the summary says how often that happened, also when every start succeeded (`lost-reloads.txt`). The network is not up at that point, so that report comes only with the last archive, on a `KITREPORT` drive, or as a photo of the summary. Do not just start the kit again: the report is what shows why a link was missing.

The `journal.txt` beside `summary.txt` has all starts of SteamOS in one, and how each but the last ended. The kernel's messages are in it again for every start.

At the end of a start, systemd gives a program 20 seconds to end and then kills it. The summary names what it had to kill (`killed.txt`), for the last start only what was left after the units had stopped. That is a note and no failure.

An update ends only at the restart after it: what changed since then is copied to the new slot, and SteamOS's migrations run there once more. What they said is in the next start's journal, so the step after an update reads it ([update-end](update-end)) and changes the update's `result` to `FAIL` if they complained, or if nothing shows that they got to their end. After step 8's update there is no further start, so nobody looks at how that one ended.

`results.txt` has every check of a step, also the ones that passed, and what was not tried. `peripherals/` has the Mac's input devices, network interfaces and Bluetooth.

`refused/` in slot B's steps has the updates that must stop before they change slot A: `no-layer` (Aurora has no layer for the build), `mounted` (slot A is mounted) and `no-count` (slot A's count of starts can't be written). `complete` in step 8 is the one after `mounted`, which must go through although a timer that ran before it is gone. `refused.txt` says what held; the files beside it have what was written to slot A's partitions, its starts and the timers, before and after. 

`cut/` in steps 5 and 6 has the updates that were stopped: in the middle of writing slot B, and at the end of `post-install.sh`, when slot B's GRUB is written but its starts are not given back yet.

**This is no power cut.** The kit kills SteamOS's updater, and the kernel then still writes everything to the disk that the updater had handed over. A real loss of power also loses that, and can leave a file system or a partition table half written. The kit cannot test it: its disk is in RAM and would be gone too. It takes a disk on USB and a person who switches the Mac off.

## With nobody at the Mac

Start `receive-report` first, then the kit with `kit.report=`. The network must be a cable: Ethernet, a USB adapter, or Thunderbolt. With `kit.report=`:

- The first boot waits up to two minutes for a network that leads to SteamOS. Without one, step 1 fails and says what was missing. The installer's Wi-Fi menu does not open.
- About once a minute there is a sign of life, such as `alive: step 1-install, 12 min since the kit started, 1840 MB received in this start`. If they stop for more than five minutes, the network is gone or the Mac hangs. After a hang the watchdog restarts the Mac, and the kit is gone.
- Each step sends the report so far, and `receive-report` prints the step's result.
- When the summary is on the screen, the kit brings the network up once more by itself and sends everything as `N-summary`, where N is the last step it began. That one also has what cannot be sent earlier: a start that ended in emergency mode, and in `next-start.txt` what the disk starts after a step that cut off an update. It tries until the Mac restarts (`kit.wait`), and says on the screen if nothing has arrived after a minute.

`receive-report` keeps the signs of life in `alive.txt`. An archive that ends in `.part` broke off on its way.

Before the first boot there is no network, and a stop is only on the screen. So each reason has a time of its own until the Mac restarts, and the computer that started the kit can tell them apart: take the time from the end of `load` until the Mac's serial device is back, less what the Mac needs to start the kernel and to restart.

| Seconds | Why the kit stopped |
| --- | --- |
| less than 60 | no stop: the kernel did not get to the kit, broke (it restarts after 10 seconds), or hung (the watchdog's 30). Or the first boot started, and the udev rule saw a device that could be internal storage: that restarts at once, a few seconds after `load` on a fast Mac |
| 60 | the kernel arguments could not be read |
| 80 | a kit with `--audio` |
| 100 | `storage-guard` refused: the Mac's own storage could be reached |
| 120 | there is no watchdog |
| 140 | the kit's Boot image does not mount |
| 160 | the first-boot system does not mount |
| 180 | no overlay for it |
| 200 | the kit's own files or mounts are not in it |
| 220, after the test disk's own time | the test disk could not be made. This one tries to send its reason too, as `0-summary` |
| `kit.wait` or more | the first boot started, and the summary was on the screen |

**When to reset the Mac.** `load` starts the Mac's watchdog right before the kernel, for 178 seconds. The kernel feeds it as soon as its driver is there, until the kit's first program takes over. So a kernel that dies early restarts the Mac, unless `load` said that aura can't start this Mac's watchdog. One that only waits for something, forever, stays. Without any network the kit still ends by itself: at most five minutes until the first boot starts, two minutes in which that waits for a network, and `kit.wait` with the summary on the screen. If one of its programs hangs before the first boot, the watchdog is no longer fed after 15 minutes. So if there was no sign of life, and the Mac's serial device is not back 20 minutes after `load` ended (or `kit.wait` and ten minutes, if that is longer), only a reset from outside helps. That is for whoever looks after that Mac to do, and never sooner: the kit may be writing its report. After a sign of life, a hang restarts the Mac by itself.

**Have a computer ready for the Mac when the kit ends, also after a pass.** The Mac restarts then. If it has a Stage 1 that waits for a computer, that restarts the Mac again and again, every 178 seconds, until it gets a proxy request; an open serial port is not enough. Up to 1.0.0b13, aura does not clear the Mac's own count of failed starts on most chips, and after a few of these the Mac stops in recoveryOS. [hold-stage1](hold-stage1) is that computer's part. Start it on the computer that started the kit, as soon as `load` has ended, and leave it running:

```
./hold-stage1 aura/proxyclient '/dev/serial/by-id/usb-Aurora_Silicon_aura_uartproxy_*_SERIAL-if00'
```

SERIAL is the Mac's serial number: other Macs on the same computer must not match. Each time the Mac's Stage 1 comes up, it sends the request that turns the watchdog off, sets the count to 0 and says what it was. It starts nothing on the Mac. Stop it with Ctrl-C before you use another proxy tool; when one opens the device, it ends by itself.

## Without a screen

A Mac mini or Studio may have no screen, or one that is asleep when the Mac starts. It can still run the installation, the first start of each slot, the count of starts, the updates and the way back: SteamOS confirms a start without anybody logged in. Game Mode needs a screen. At every start of SteamOS the kit looks for one before Game Mode ([screen](screen)): an output of the Mac's display controller with something connected. The picture the Mac's firmware leaves behind counts for nothing, since the kernel always calls that one connected.

Without a screen, Game Mode is not started, and none of what needs it is tried: its session, Steam, PipeWire, the panel, `kit.hold`. The storage guard, the GPU's driver, the sound devices and the peripherals are checked as always. The signs of life of these starts and the summary say `no screen: Game Mode was not tried`, and the test can end with `RESULT: PASS, not tried: Game Mode (no screen)`. That is no word on whether Game Mode works.

With a screen connected, a Game Mode that does not start is a failure. So it is when the display controller is switched on and its driver shows no output, when a Mac with a built-in screen shows nothing on it, and when a screen is connected only after Game Mode was left out.

## A MacBook's screen and keyboard

A MacBook's display controller scales other sizes to the panel, and gamescope offers them to Steam. The first checks in slot A choose each size as Steam does, look at what the kernel then shows, and go back to the panel's own ([panel](panel)). Each stays for 15 seconds: does the picture fill the panel? A size the panel does not show leaves the screen dark for only that long. Then a test window at the smallest size gets a frame limit of 60. The next start is with that size saved, and after it the panel's own is back.

The keyboard's light is tried with a keyboard that is only software: Shift with the brightness keys must change the light and not the screen.

With a person at the Mac, `kit.hold=MINUTES` waits after that at the smallest size and notes what the brightness keys do. It writes down no other key. `kit.sleep=s2idle` then also puts the Mac to sleep after two minutes. With the RAM disk, everything stays in RAM and no disk is needed for that. With `kit.disk=usb`, SteamOS runs from the drive, which may not come back after sleep: test sleep in a start of its own, from RAM. In `deep` sleep the Mac wakes through its own installed boot object, which the kit neither brings nor checks: if that does not know this way back, the Mac starts its own system and the kit is gone. Wake it with the power button; if it stays dark, hold the button until it is off. The watchdog stands still while a Mac sleeps, so it does not help there. The report is sent before the sizes and before the sleep.

A MacBook's trackpad and light sensor need the Mac's own firmware, as Wi-Fi does (see above). Without it the keyboard works, but its light does not follow the room.

## Windows programs

With `kit.windows=1` the first checks in slot A end with real Windows programs ([windows](windows)). Nobody has to sign in to Steam: the Mac downloads GE-Proton for ARM and a small game from GitHub, and Proton's container, the Steam Linux Runtime, from Valve, 1 GB together ([windows-sources](windows-sources)). Not Valve's Proton, because 11.0-3 crashes on an M4 and Experimental needs a sign-in. So this says nothing about these two.

[windows-test.cpp](windows-test.cpp) is built for 64- and 32-bit x86. With Direct3D 12 and with Direct3D 11 it draws a picture and computes numbers on the GPU, reads both back and compares them, then shows 600 frames of 1000 draws each in a window. A third test looks at the processor that FEX makes of the Mac's: the old floating point unit, additions by four threads at once, and the order in which another thread sees two writes.

The game is "Platformer 3D", one of the Godot engine's own demos, in the engine's 64- and 32-bit builds for Windows. [windows-game.gd](windows-game.gd) plays it for 20 seconds: it runs, jumps, shoots and collects coins, compares a view of the level with the one it must be, and counts the frames. It does that with Direct3D 12 and with Vulkan, and opens no sound device. (With Direct3D 11 the engine takes minutes to compile its shaders in Wine.)

All of that runs twice: first with the FEX that comes with that Proton, then with Aurora's. Before the second round the kit does what Steam does when it installs a Proton, and SteamOS must put Aurora's FEX into it by itself. A failure in both rounds is one of Proton, the GPU's driver or the kernel; one in the second round alone is Aurora's FEX.

`results.txt` has a line for each result, and the speed: compare the two rounds with each other, not with a game. `windows/` has what the programs and Proton wrote, a picture of each window, and what the game's camera saw (`game.png`). The downloads and the prefixes are deleted at the end. A Windows program that fails does not end the test, but a GPU fault does, as always.

To run this and nothing after it, add `kit.stages=install`.

## Games

Two games have never run on a Mac with this layer: Transport Fever 3 with 4x MSAA, which the layer's Mesa fix for multisampled render targets is for (M5 generation GPUs), and Balatro. They need a person who owns them, so start the kit with `kit.hold=60`, and with a USB drive as the test disk: Transport Fever 3 does not fit in RAM.

1. Wait until the welcome screen has been there for four minutes, then sign in to Steam. The account is on the test disk only. A RAM disk is gone after the restart; erase a USB drive.
2. Install Balatro and start it. Play a hand. Quit from its menu.
3. Install Transport Fever 3. In its settings, choose 4x MSAA, then load a map and move the camera for two minutes. Look for square blocks with wrong colours, which is what the fix is for.
4. Take a photo of anything wrong. The kit collects the rest when the time is up: the games' logs and crashes in `games.txt`, GPU faults in `kernel-faults.txt`.

To go on before the time is up, `touch /run/kit-continue` as root.
