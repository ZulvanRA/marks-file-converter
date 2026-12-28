# Window: pywebview, not Electron or Tauri

The converter is Python and its PDF and OCR engines have no equal in JavaScript or Rust. Marks therefore stays one Python program that shows its interface in the WebView2 already in Windows. Electron or Tauri would add a second runtime and still need Python beside it. The price: Marks runs on Windows only, and a small local web server has to be protected (secret token, host check, strict content policy).
