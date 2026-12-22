# Testing the speakers without sound

For a run of the built-in speakers' protection ([design.md](design.md#built-in-speakers)) on a Mac that must stay silent.

**"0.00 and muted" protects nothing here.** aurora-audio's `aurora-speaker-default.lua` takes a saved volume of 0 for a fault, muted or not, and sets 50 % and unmuted each time the speakers' output is made. It is made again at every restart of PipeWire, and `speakers-off` and speakerguardd restart PipeWire. A mute saved at a volume above 0 stays, but no step may depend on that either.

Steam, browsers and everything else that could play stay closed from the first step to the last. Go on only when a step showed exactly what it says. If it did not, or if anything is heard, turn the Mac off.

## 1. Without speakerguardd

This layer turns the speakers on by itself at the first start with a network, and the installer restarts straight into Game Mode. So the Mac needs these kernel arguments before SteamOS starts for the first time. In macOS, once Aurora Installer is done and before the Mac starts the new system, put this one line into the file `aurora/steamos-cmdline` on the ESP (`diskutil mount` makes it readable, as for [the first boot's report](../README.md#testing-on-a-mac)):

```
systemd.unit=multi-user.target systemd.mask=speakerguardd-v2.service systemd.mask=aurora-speaker-upgrade.service
```

The first boot stops if it cannot use the file. Every slot that is set up later gets the arguments too, so the file stays there until the end of the test. Where SteamOS is already installed, the file changes nothing by itself: there, also add the line to the end of the arguments after `linux /aurora/vmlinuz` in `/efi/EFI/steamos/grub.cfg`, and restart.

**An installed SteamOS without the speakers yet** gets them with an update, and the layer that is running does that update. If `grep steamos-cmdline /usr/lib/steamos-aurora/slot-setup` prints nothing, that layer ignores the file: the new slot would start Game Mode without the arguments. So before that update, as root:

```
systemctl mask speakerguardd-v2.service aurora-speaker-upgrade.service
```

systemd says that it does not know them yet; the update keeps the masks. Install the update, but do not restart. First add the line to the new slot as well:

```
mount /dev/disk/by-partsets/other/efi /mnt
```

There it goes to the end of the arguments after `linux /aurora/vmlinuz` in `/mnt/EFI/steamos/grub.cfg`. Then `umount /mnt`, and restart.

`multi-user.target` starts neither Game Mode nor Steam, and stays until the test is over. Log in on the console as `steamos`, which has no password yet. `cat /proc/cmdline` must end with that line; otherwise turn the Mac off. As root, make the rest last. Always stop the two before masking them: a mask does not stop a service that runs.

```
systemctl stop speakerguardd-v2.service aurora-speaker-upgrade.service
systemctl mask speakerguardd-v2.service aurora-speaker-upgrade.service
systemctl --global mask pipewire.socket pipewire.service pipewire-pulse.socket pipewire-pulse.service wireplumber.service speakerguardd-v2-session.service
```

**Then close the speakers to everyone but root.** PipeWire opens their PCM for some milliseconds when it starts with speakerguardd's graph. That happens before anything plays, and the amplifiers may power up. A udev rule prevents it. The second file is for an update of SteamOS, which otherwise drops the rule:

```
echo 'SUBSYSTEM=="sound", KERNEL=="pcmC*D[01]p|pcmC*D2c", ATTRS{id}=="Apple[JK][0-9]*", OWNER:="root", GROUP:="root", MODE:="0600", TAG-="uaccess"' > /etc/udev/rules.d/72-aurora-speakers-closed.rules
echo /etc/udev/rules.d/72-aurora-speakers-closed.rules > /etc/atomic-update.conf.d/72-aurora-speakers-closed.conf
```

PCM 1 is the speakers' own, and 2 records what they report. PCM 0 is the headphone jack's, and on many Macs the driver sends that to the speakers too until something switches it over. PipeWire takes only a card it can open completely. So as long as the rule is there, a jack on the speakers' card has no sound either; a jack with a card of its own (`AppleJack`) has.

`systemctl unmask` cannot lift the two `systemd.mask=` arguments, and step 2 has to. So delete those two from `/efi/EFI/steamos/grub.cfg`, not from the file on the ESP, and restart. No program can play now except directly through ALSA, and only root on the speakers:

- `pgrep -a pipewire` prints nothing.
- `ls /run/speakerguardd-graph/pipewire` finds nothing.
- **The rule holds:** `stat -c '%a %U %n' /dev/snd/pcm*` says `600 root` for `D1p` of the speakers' card, and for its `D0p` and `D2c` where it has them. `ls -l /proc/asound | grep Apple` shows its number. As `steamos`, `test -e /dev/snd/pcmC0D1p && ! test -r /dev/snd/pcmC0D1p && echo closed` says `closed`, with that number after the `C` in both places. Look again after every restart. If it does not hold, udev may have missed the file: `udevadm control --reload`, then `udevadm trigger --settle --action=add --subsystem-match=sound`.

## 2. speakerguardd, without PipeWire

The self-check sends zeros to the amplifiers, on Macs whose speakers report voltage and current. That powers them up. Whether this clicks is not known. On a Mac without such a report, such as the J773g, nothing opens the speakers in this step. The rule from step 1 does not stop the self-check, which runs as root.

Not yet on J716, K114 and J773g: `aurora-speaker-upgrade` cannot finish there before Aurora's packages contain aurora-silicon/speakerguardd#466.

```
systemctl unmask speakerguardd-v2.service aurora-speaker-upgrade.service
systemctl start aurora-speaker-upgrade.service
```

- `systemctl is-active speakerguardd-v2.service` says `active`, or the journal says why this Mac's speakers are refused. Then `ls /run/speakerguardd-graph/pipewire` finds nothing and the test ends here.
- The speakers' PCM is closed: `cat /proc/asound/Apple*/pcm1p/sub0/status` says `closed`. Look again after each of the following. This shows only the moment: it also says `closed` right after something had the PCM open.
- After `systemctl kill --kill-whom=main -s KILL speakerguardd-v2.service` it is active again within seconds, and `ls /run/speakerguardd-graph/pipewire` still finds the graph.
- After `systemctl stop speakerguardd-v2.service` the graph goes within a minute. After `systemctl start speakerguardd-v2.service` it is back.
- When it cannot start again, the graph goes within three minutes, and `systemctl is-failed steamos-aurora-speakers-off.service` does not say `failed`:

  ```
  mkdir -p /run/systemd/system/speakerguardd-v2.service.d
  printf '[Service]\nExecStart=\nExecStart=/usr/bin/false\n' > /run/systemd/system/speakerguardd-v2.service.d/90-test.conf
  systemctl daemon-reload; systemctl restart speakerguardd-v2.service
  ```

  Without that file the graph is back after this. systemd counts the failed starts of the last two minutes, and refuses another one until they are forgotten:

  ```
  systemctl daemon-reload; systemctl reset-failed speakerguardd-v2.service; systemctl restart speakerguardd-v2.service
  ```

## 3. With PipeWire, the amplifiers not connected

`speakerguardd-v2-session.service` stays masked. It alone connects the graph with the amplifiers, and without its report speakerguardd never asks the kernel to release them. The rule from step 1 stays too. Without it PipeWire opens the speakers' PCM in this step, and `/proc/asound` is too slow to show that. So first see again that the rule holds.

```
systemctl --global unmask pipewire.socket pipewire.service pipewire-pulse.socket pipewire-pulse.service wireplumber.service
```

Restart, and see once more that the rule holds, before any of the commands below: `wpctl`, `pw-cli` and `pw-cat` start PipeWire if it is not running yet. As the user `steamos`:

- `journalctl --user -b -u pipewire.service | grep 'playback open failed'` says `Permission denied`: PipeWire tried the speakers and could not open them.
- `wpctl status` lists `sgv2.voicing.<model>`. This is the speakers' output, and programs can choose it. It must lead nowhere yet:
- `pw-cli ls Node | grep -F sgv2.speaker.` prints nothing. That is the amplifiers' own node, past the protection, and PipeWire cannot make it while the rule is there.
- Zeros into `sgv2.voicing.<model>` play to their end: `head -c 1920000 /dev/zero | pw-cat --playback --raw --target sgv2.voicing.<model> -`.
- As root, with speakerguardd taken away as in step 2: `wpctl status` has no speakers any more.

## 4. With the amplifiers

Only with the go-ahead of whoever is responsible for that Mac. From here on everything that plays is heard, and the volume starts at 50 %. **The rule goes first**, because with it nothing can reach the amplifiers. At the next start of PipeWire they may power up. As root:

```
rm /etc/udev/rules.d/72-aurora-speakers-closed.rules /etc/atomic-update.conf.d/72-aurora-speakers-closed.conf
systemctl --global unmask speakerguardd-v2-session.service
systemctl reboot
```

- `stat -c '%a %U %n' /dev/snd/pcm*` no longer says `600` for the speakers' card.
- The first run plays zeros only, as in step 3. The PCM is open while they play, and closed some seconds later.
- Never name `sgv2.speaker.<model>` as a target. By speakerguardd's sources the kernel refuses to play there without its grant, but nobody has tested that here.

## Afterwards

These steps leave a Mac whose speakers stay silent. The order matters: masking a service does not stop one that runs, and Game Mode must not start before that is certain.

1. As root, stop the two services and mask everything of step 1 again. If step 4 took the udev rule away, also run step 1's two `echo` lines again. Then restart:

   ```
   systemctl stop speakerguardd-v2.service aurora-speaker-upgrade.service
   systemctl mask speakerguardd-v2.service aurora-speaker-upgrade.service
   systemctl --global mask pipewire.socket pipewire.service pipewire-pulse.socket pipewire-pulse.service wireplumber.service speakerguardd-v2-session.service
   ls /etc/udev/rules.d/72-aurora-speakers-closed.rules /etc/atomic-update.conf.d/72-aurora-speakers-closed.conf && systemctl reboot
   ```

2. See that nothing is left. `pgrep -a pipewire` and `pgrep -af speakerguardd` print nothing, `systemctl is-active speakerguardd-v2.service` says `inactive`, `ls /run/speakerguardd-graph/pipewire` finds nothing, and the rule holds as in step 1.
3. Only then take the arguments out. Delete `systemd.unit=multi-user.target` from `/efi/EFI/steamos/grub.cfg`: removing the file on the ESP does not change a slot that is already set up. Leave the two `systemd.mask=` in `/esp/aurora/steamos-cmdline` if the Mac has to stay silent, so that a new installation does too; otherwise remove the file. Restart. Game Mode starts, without any sound.

**The rule stays as long as the Mac has to be silent**, not only for the test. Without it any program can open the speakers' PCM, and PipeWire does so each time it starts with speakerguardd's graph. To give the speakers back, delete its two files as in step 4 and restart.

**PipeWire again needs its own go-ahead** from whoever is responsible for that Mac. With PipeWire's units unmasked, `speakerguardd-v2-session.service` still masked and the rule in place, the built-in speakers stay silent, but Steam and every other program can play through HDMI and DisplayPort, a headphone jack with a card of its own, USB and Bluetooth, at the volume saved for each. **An update of SteamOS does the same:** it keeps the two services masked, but not PipeWire's units (`/etc/systemd/user` is not on SteamOS's list of files to keep). The rule is kept only because of its second file; that is read from SteamOS's scripts and not tested, so see in the new slot that it holds. Mask PipeWire's units again before Game Mode starts there: with `systemd.unit=multi-user.target` in `/esp/aurora/steamos-cmdline` before the update, it does not start by itself. That needs a running layer that knows the file (step 1).
