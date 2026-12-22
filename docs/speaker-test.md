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

`systemctl unmask` cannot lift the two `systemd.mask=` arguments, and step 2 has to. So delete those two from `/efi/EFI/steamos/grub.cfg`, not from the file on the ESP, and restart. No program can play now except directly through ALSA:

- `pgrep -a pipewire` prints nothing.
- `ls /run/speakerguardd-graph/pipewire` finds nothing.

## 2. speakerguardd, without PipeWire

The self-check sends zeros to the amplifiers, on Macs whose speakers report voltage and current. That powers them up. Whether this clicks is not known. On a Mac without such a report, such as the J773g, nothing opens the speakers in this step.

Not yet on J716, K114 and J773g: `aurora-speaker-upgrade` cannot finish there before Aurora's packages contain aurora-silicon/speakerguardd#466.

```
systemctl unmask speakerguardd-v2.service aurora-speaker-upgrade.service
systemctl start aurora-speaker-upgrade.service
```

- `systemctl is-active speakerguardd-v2.service` says `active`, or the journal says why this Mac's speakers are refused. Then `ls /run/speakerguardd-graph/pipewire` finds nothing and the test ends here.
- The speakers' PCM is closed: `cat /proc/asound/Apple*/pcm1p/sub0/status` says `closed`. Look again after each of the following.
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

`speakerguardd-v2-session.service` stays masked. It alone connects the graph with the amplifiers, and without its report speakerguardd never asks the kernel to release them.

```
systemctl --global unmask pipewire.socket pipewire.service pipewire-pulse.socket pipewire-pulse.service wireplumber.service
```

Restart. As the user `steamos`:

- `wpctl status` lists `sgv2.voicing.<model>`. This is the speakers' output, and programs can choose it. It must lead nowhere yet:
- `pw-link -l | grep sgv2.speaker` prints nothing, and the PCM is closed.
- Zeros into it, `head -c 1920000 /dev/zero | pw-cat --playback --raw --target sgv2.voicing.<model> -`: the PCM stays closed while they play.
- Never name `sgv2.speaker.<model>` as a target. It is the amplifiers' own node, past the protection. By speakerguardd's sources the kernel refuses to play there without its grant, but nobody has tested that here.
- As root, with speakerguardd taken away as in step 2: `wpctl status` has no speakers any more.

## 4. With the amplifiers

Only with the go-ahead of whoever is responsible for that Mac. From here on everything that plays is heard, and the volume starts at 50 %. The first run plays zeros only, as in step 3, with `speakerguardd-v2-session.service` unmasked and the Mac restarted. The PCM is then open while they play, and closed some seconds later.

## Afterwards

These steps leave a Mac whose speakers stay silent. The order matters: masking a service does not stop one that runs, and Game Mode must not start before that is certain.

1. As root, stop the two services, mask everything of step 1 again, and restart:

   ```
   systemctl stop speakerguardd-v2.service aurora-speaker-upgrade.service
   systemctl mask speakerguardd-v2.service aurora-speaker-upgrade.service
   systemctl --global mask pipewire.socket pipewire.service pipewire-pulse.socket pipewire-pulse.service wireplumber.service speakerguardd-v2-session.service
   systemctl reboot
   ```

2. See that nothing is left. `pgrep -a pipewire` and `pgrep -af speakerguardd` print nothing, `systemctl is-active speakerguardd-v2.service` says `inactive`, `ls /run/speakerguardd-graph/pipewire` finds nothing, and the speakers' PCM is closed.
3. Only then take the arguments out. Delete `systemd.unit=multi-user.target` from `/efi/EFI/steamos/grub.cfg`: removing the file on the ESP does not change a slot that is already set up. Leave the two `systemd.mask=` in `/esp/aurora/steamos-cmdline` if the Mac has to stay silent, so that a new installation does too; otherwise remove the file. Restart. Game Mode starts, without any sound.

**PipeWire again needs its own go-ahead** from whoever is responsible for that Mac. With PipeWire's units unmasked, and `speakerguardd-v2-session.service` still masked, the built-in speakers stay silent, but Steam and every other program can play through HDMI and DisplayPort, the headphone jack, USB and Bluetooth, at the volume saved for each. **An update of SteamOS does the same:** it keeps the two services masked, but not PipeWire's units (`/etc/systemd/user` is not on SteamOS's list of files to keep). So mask those again before Game Mode starts in the new slot: with `systemd.unit=multi-user.target` in `/esp/aurora/steamos-cmdline` before the update, it does not start by itself. That needs a running layer that knows the file (step 1).
