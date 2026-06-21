# App icons

Tauri needs icons referenced in `tauri.conf.json` (`32x32.png`, `128x128.png`,
`128x128@2x.png`, `icon.icns`, `icon.ico`). Generate them all from a single 1024×1024
source PNG with:

```bash
npm run tauri icon path/to/source-1024.png
```

This writes the full icon set into this folder. (Icons are not committed; generate them
locally before `npm run tauri:build`.)
