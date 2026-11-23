# steamos-aurora

Valve's SteamOS for ARM on Apple silicon Macs with Aurora's hardware support. Proof of concept, not yet run on hardware. See [docs/design.md](docs/design.md).

This repository contains no Valve software. Its tools download SteamOS from Valve and verify Valve's signature on it.

- `lib/valve-bundle.sh`: split, verify, unpack and rebuild Valve's RAUC bundles.
- `tools/fetch-steamos RELEASE DIR`: fetch and verify one release (`releases/`) on a development machine.
