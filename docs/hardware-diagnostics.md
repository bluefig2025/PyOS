# Hardware diagnostics

From the trusted text console or a full-system PyTerminal run the following read-only queries.

~~~sh
cat /proc/build
cat /proc/cmdline
pyhardware --firmware --cpu --memory
pyhardware --pci --resources
pyhardware --acpi --interrupts
pyhardware --usb --input
pyhardware --graphics --storage
pyhardware --errors
pyhardware --json
~~~

The read-only `/proc/pyhardware` provider generates a JSON snapshot of the same data. In PyShell, `pyhardware --save /tmp/hw.json` chooses a new RAM file. In PyTerminal use `pyhardware --json > /tmp/hw.json` with a fresh filename. Read it with `cat`, capture the serial log or photograph the display. The report can contain device identities, addresses and build information. Review before sharing.

For a lab VM with an explicitly attached, mounted, writable external data volume, verify its identity with `mount` and `cat /proc/partitions` first. Choose an unused filename, copy the RAM file with `cp /tmp/hw.json /home/user/lab-hw.json` only if that home is the intended external volume, then `sync` and shut down normally. The live USB reader cannot write a report back to the boot stick. Protected Chromebook mode has no writable internal block device. Keep that protection active and use the screen or serial path. No export runs automatically.
