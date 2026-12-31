# Ducky keyboards that work in Linux but fail before boot

**[Start with the LLM prompt](PORTING_PROMPT.txt)** · [Field guide (PDF)](Ducky_HID_Guide.pdf) · [Offline inspection tool](ducky_hid.py) · [Worked example](#worked-example)

A keyboard can send six keys at once (6KRO) without telling UEFI that it supports the USB HID boot protocol. Linux can interpret a detailed HID report descriptor. Some pre-boot drivers look for a simpler signal first: an interface advertising **`03/01/01`** (HID / boot subclass / keyboard).

The first question for your keyboard is **which interface sends ordinary keys, and how does it identify itself?** You can investigate that without a firmware file or a flash tool.

> **Scope:** The diagnostic method applies across models. The scanner recognizes some firmware layouts. The builder reproduces one tested image only. No firmware is included. This is an independent community project.

## Start with your keyboard

Copy [PORTING_PROMPT.txt](PORTING_PROMPT.txt) into a new chat. Fill in what you know below. The prompt asks the model to request one missing observation at a time, explain what it rules out and stop if the evidence points elsewhere. You can also follow the same steps manually.

```text
Model, layout, board revision and firmware version:
Host, operating system and USB VID:PID:
Where input fails (UEFI Setup, password prompt, boot menu, OS):
Direct connection vs hub or dock:
Does another wired keyboard work on that port?
Rollover setting and result after a cold start:
```

Leave unknown fields blank. Do not share passwords, typed-key logs, personal serial numbers or proprietary firmware publicly. You only need the Python script if you reach offline image inspection.

### 1. Rule out the connection

Try the keyboard directly on the host. Compare a basic wired keyboard on the same port. Use arrow keys in UEFI Setup rather than typing a password for testing. If your model documents a 6KRO mode, compare it with the original setting after reconnecting. Change one variable at a time.

### 2. Read the interfaces

On Linux, find your keyboard in `lsusb`. Replace the placeholder below with its actual USB ID. No firmware is required.

```bash
lsusb
USB_ID=vvvv:pppp  # replace with your device ID
sudo lsusb -v -d "$USB_ID" | grep -E 'bInterface(Number|Class|SubClass|Protocol)|bEndpointAddress|wMaxPacketSize'
```

Read each interface separately. The three codes below are hexadecimal class / subclass / protocol. Interface numbers vary by model.

| Observation | Next step |
| --- | --- |
| The keyboard works directly, or multiple keyboards fail on the same port | Investigate the dock, host and USB initialization first. |
| A keyboard interface already advertises `03/01/01` | Check report routing, timing and protocol handling. Reapplying the same flag cannot help. |
| Keyboard reports exist but no interface advertises `03/01/01` | Compare the HID report layouts and determine which interface actually carries input. |
| Only a 64-byte endpoint or a 6KRO label is known | Gather report descriptors. Neither establishes the actual report format. |

For the report descriptors, use uppercase four-digit vendor and product IDs in the path below. The resolved paths distinguish interfaces. These files describe formats, not live keystrokes.

```bash
for d in /sys/bus/hid/devices/0003:VVVV:PPPP.*; do
  [ -f "$d/report_descriptor" ] || continue
  readlink -f "$d"
  hexdump -C "$d/report_descriptor"
done
```

A common eight-byte layout contains eight modifier bits, one reserved byte and six key slots, with no leading report ID. That is a useful clue. A device can use different layouts in boot and report modes. Check what happens after `SET_PROTOCOL` and which interface carries ordinary keys before proposing a change.

### 3. Inspect a different firmware offline

If the evidence points to a descriptor mismatch, get a verified raw image for **your exact board** using its documented extraction method. With Python 3.9+ and no extra packages:

```bash
python3 ducky_hid.py inspect other-stock.bin
```

This command writes nothing. It searches for USB configurations in raw data and in candidate compressed blocks matching the example's format. A match can be stale or unused. No match is inconclusive. Compare the output with live descriptors and independently verify the startup routine, address units and block boundaries.

**Stop if you cannot establish which data the device uses.** Never borrow another board's offsets, boot keys, image length or flash settings. A new build profile needs its own input hash, exact field checks, verified recovery path and complete decoded diff. Keep the existing profile's checks intact.

### Share a result

Open an issue with the filled-in checklist, sanitized interface table and any relevant inspection output. Include the raw image SHA-256 if known. State which results were observed on hardware and which were inferred offline. Negative results help distinguish host issues from keyboard firmware issues.

## Worked example

### Ducky One 3 SF RGB V1.16 on a ThinkPad X13 AMD

This section documents **one keyboard**. The owner reported no input at the UEFI password prompt or in GRUB, even directly connected with DIP2 ON (6KRO). Linux input worked. After the patch, UEFI, GRUB and Linux input worked both directly and through a Lenovo 40AY dock. Linux modifiers and special characters also worked. NKRO during boot remains untested.

| Reference hardware | Value |
| --- | --- |
| USB ID and firmware | `3233:5311` · `DK-V1.16-251110` |
| Controller and bootloader | NUC1261SG4AE · LDROM `0x33` |

| Interface | Stock | Patched | Decoded edit |
| --- | --- | --- | --- |
| 1 — 6KRO | `03/00/01` | `03/01/01` | `0x1BF` · set boot subclass |
| 3 — extended keyboard | `03/00/01` | `03/00/00` | `0x1F2` · clear protocol on a non-boot interface |

Interface 3 still identifies as a keyboard through its report descriptor. Both edits were tested together. Their individual effects were not isolated.

### Why recompress?

The startup code expands a 624-byte stream at raw offset `0xA54E` into 1,044 bytes. The two offsets above refer to the **decoded block**. A literal in the compressed stream can supply multiple interfaces through back-references. Editing it directly changed three subclasses in an offline experiment.

The script decodes the block, edits two fields and uses a shortest-path encoder. The interface 1 edit alone required 625 bytes with this encoder. The combined change fits in 624 bytes. The script decodes the output again and checks the full difference. Code, initialization header, endpoints and HID report descriptors remain unchanged.

### Reproduce this specific build

Use your own original SF RGB V1.16 updater in a fresh directory alongside the script. The tool reads the EXE as data and never accesses USB. If you have the exact raw stock image, skip extraction. Existing outputs are never overwritten.

```bash
python3 ducky_hid.py extract Ducky_One_3_SF_RGB_V1.16.exe stock.bin
python3 ducky_hid.py inspect stock.bin
python3 ducky_hid.py build stock.bin boot.bin
python3 ducky_hid.py inspect boot.bin
sha256sum stock.bin boot.bin
```

Expected decoded changes in decimal: `[(447, 0, 1), (498, 1, 0)]`. Both files are 42,942 bytes. The ISP tool displayed 42,944 bytes during the test. Do not pad the files.

| File | SHA-256 |
| --- | --- |
| Original updater EXE | `cae6e350762b7eb5ecf82d4213aba2fde3d9fc974933675b80d930bdbaa863cc` |
| `stock.bin` | `966742624d64e5d6de7efed1dc10ff7e080f5e99298397409cfb5264b5568844` |
| `boot.bin` | `d708df0db218113937d317723063f3d126fdaced3cbf617d172fc37c20b8a14e` |

### Recovery and limits of testing

Flashing can erase settings or leave a keyboard unusable. On this SF, holding D + L while connecting opened LDROM as `0416:3f00`. That generic ID cannot identify the model. The owner reinstalled stock firmware and re-entered LDROM successfully. Recovery after a broken application was not tested. Keep the Windows updater closed during checks because it may start writing automatically.

The firmware version string did not change. The owner verified the live interface triplets, then tested input. See the [field guide](Ducky_HID_Guide.pdf) for the read-only checks and recovery notes.

## References

- [USB-IF HID 1.11](https://www.usb.org/sites/default/files/hid1_11.pdf) — §§ 4.2–4.3 and Appendix F.3.
- [mdmower/ducky-one3-isp](https://github.com/mdmower/ducky-one3-isp) — separate tools for supported One 3 bootloaders.
