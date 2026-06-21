// Aegis Agents desktop shell.
// Spawns the bundled FastAPI backend (PyInstaller sidecar) on a loopback port and keeps
// it alive for the app's lifetime; the WebView loads the statically-exported Next UI,
// which talks to the local backend.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::sync::Mutex;
use tauri::{Manager, RunEvent};
use tauri_plugin_shell::process::{CommandChild, CommandEvent};
use tauri_plugin_shell::ShellExt;

const SIDECAR_PORT: &str = "8765";

struct Sidecar(Mutex<Option<CommandChild>>);

fn main() {
    tauri::Builder::default()
        .plugin(tauri_plugin_shell::init())
        .manage(Sidecar(Mutex::new(None)))
        .setup(|app| {
            let sidecar = app
                .shell()
                .sidecar("aegis-server")
                .expect("missing aegis-server sidecar binary")
                .env("AEGIS_PORT", SIDECAR_PORT)
                .env("AEGIS_HOST", "127.0.0.1");

            let (mut rx, child) = sidecar.spawn().expect("failed to spawn backend sidecar");
            app.state::<Sidecar>().0.lock().unwrap().replace(child);

            // Surface sidecar logs to the app console for debugging.
            tauri::async_runtime::spawn(async move {
                while let Some(event) = rx.recv().await {
                    match event {
                        CommandEvent::Stdout(line) | CommandEvent::Stderr(line) => {
                            println!("[backend] {}", String::from_utf8_lossy(&line));
                        }
                        _ => {}
                    }
                }
            });
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("error while building Aegis Agents")
        .run(|app_handle, event| {
            // Ensure the backend process is terminated when the app exits.
            if let RunEvent::ExitRequested { .. } = event {
                if let Some(child) = app_handle.state::<Sidecar>().0.lock().unwrap().take() {
                    let _ = child.kill();
                }
            }
        });
}
