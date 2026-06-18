# USBbootINSTALL-macOS
A Python-based graphical user interface (GUI) for creating bootable macOS USB installers with real-time heartbeat progress indicators and built-in sleep prevention.
# instalMacOSusb

`instalMacOSusb` is a lightweight, native graphical tool written in Python that simplifies the process of creating bootable macOS USB installers. It wraps Apple's official `createinstallmedia` tool into a user-friendly interface while solving common pain points faced by power users and system administrators.

### ✨ Key Features
* **Smart Hardware Detection:** Automatically parses and displays actual retail USB drive names instead of generic factory product codes.
* **Built-in Heartbeat Indicator:** Keeps you informed by printing live status updates every 15 seconds, ensuring you know the process is running even during long file copies.
* **Sleep Prevention:** Automatically activates macOS `caffeinate` to prevent your Mac from going to sleep mid-process.
* **Safety First:** Verifies installer integrity via SHA-256 checksums and automatically unmounts/ejects the drive safely upon completion.
