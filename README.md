# IT Share — Lossless Local Wi-Fi File Transfer

Fast, 100% offline **Windows ↔ Phone** local Wi-Fi file transfer via QR code — zero phone app installation required, zero quality compression.

## Highlights
- **Zero Phone App Needed:** Scan the QR code with iPhone Safari, Android Chrome, or iPad to open the Arabic RTL mobile web app instantly.
- **100% Lossless Streaming:** Chunked 1 MiB streaming uploads & downloads (plus on-the-fly streaming ZIP for batch PC → Phone downloads) keep RAM low even for multi-GB 4K videos.
- **Arabic RTL & Theme Sync:** Signature Turquoise (`#00BFA5`) Light & Dark modes that follow the OS theme automatically with a 1-click manual toggle.
- **Unicode & Security:** Preserves Arabic filenames, auto-renames duplicates (`file (1).jpg`), blocks path traversal, and includes an optional 4-digit PIN lock.
- **Instant Clipboard:** Bidirectional text & link sharing between Windows and connected phones in real time via WebSocket.

## Quick Start
```bash
pip install -r requirements.txt
python main.py
```

Run tests:
```bash
pytest -v
```

Build standalone Windows executable:
```bash
pyinstaller --clean --noconfirm IT_Share.spec
```

---
© 2026 Shahrazad. All rights reserved.
