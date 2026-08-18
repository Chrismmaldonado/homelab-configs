# LUKS + TPM2 + duress on the OptiPlex

Live state (2026-08-13): **not encrypted**. Root is `/dev/sda2` ext4 on a Toshiba KSG60ZSE 512G. Kernel: `ima: No TPM chip found`. No `/dev/tpm0`. ATA Security exists on the SSD but is **frozen** after boot and **not enabled**.

Do **not** turn on OPAL/ATA passwords from a running OS. That path bricks or wipes the only disk.

## Why this was not flipped on over SSH

- Encrypting a mounted root (`cryptsetup reencrypt --encrypt`) is an offline job. Doing it live takes down Docker, Matrix, mail, Minecraft, Nextcloud.
- There is no TPM to seal a key to. `systemd-cryptenroll --tpm2-device=auto` would fail.
- `dd` over the LUKS header on **today's** disk would just destroy plaintext ext4.

## What you do in BIOS (required for TPM seal)

OptiPlex 5040, F2 on boot:

1. **Security → TPM Security** (or Intel PTT / TPM 2.0): **On**
2. Prefer **TPM 2.0**. TPM 1.2 cannot do systemd TPM2 unlock.
3. Leave **Secure Boot** off until LUKS+initramfs is proven, then you can turn it on and reseal PCRs.
4. Save, boot Ubuntu, confirm: `ls /dev/tpmrm0`

Until that device exists, the seal step is blocked.

## Offline LUKS (console / live USB)

1. Full backup (restic USB already exists — verify a restore first).
2. Ubuntu live USB, **do not mount** `/dev/sda2` read-write.
3. Backup the LUKS header **off the machine** after format (USB). Never store it on `sda`.
4. In-place encrypt (hours, ~476G):

```bash
cryptsetup-reencrypt --encrypt --type luks2 --reduce-device-size 32M /dev/sda2
```

Or: new disk, `luksFormat`, rsync, swap drives.

5. `/boot` must stay **unencrypted** on `/dev/sda1` (EFI) plus a `/boot` ext4 if you split it; initramfs needs `cryptsetup` and `tpm2`.
6. `/etc/crypttab` example once the mapper exists:

```
root UUID=<luks-uuid> none luks,tpm2-device=auto,tpm2-pcrs=7
```

7. Recovery passphrase: store in `secrets.env` as `HOMELAB_LUKS_RECOVERY` (never git). Without it, a PCR change (firmware update) is a brick.

8. Enroll TPM after first passphrase unlock:

```bash
systemd-cryptenroll --tpm2-device=auto --tpm2-pcrs=7 /dev/sda2
```

PCR 7 tracks Secure Boot state. Kernel/initramfs updates usually stay bootable; BIOS/SB changes need the recovery passphrase.

## Hardware SED vs LUKS

The Toshiba reports ATA Security, not a usable OPAL admin session from this OS. LUKS is the FDE we can actually control and TPM-seal. Stacking OPAL on top is optional later and easy to get wrong (frozen, master password, wipe).

## Duress (only works if the box is on)

Installed on the host:

```
sudo install -m 700 scripts/homelab-duress-shred.sh /usr/local/sbin/homelab-duress-shred
sudo cp scripts/homelab-duress.service scripts/homelab-duress.path /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now homelab-duress.path
```

Trigger (as root, machine **on**):

```
install -m 600 /dev/null /run/homelab-duress
# or:
HOMELAB_DURESS=1 /usr/local/sbin/homelab-duress-shred --yes
```

That wipes TPM2 LUKS slots, attempts `tpm2_clear`, overwrites LUKS headers if present, then force-poweroff. If the disk is still plaintext ext4, it **refuses to dd** so a panic does not delete the homelab.

A warrant that pulls the plug first still gets a cold disk. That is the limit you already named.
