//! The desktop shell around the consent form builder.
//!
//! The window is the same page that runs on the web; the only thing the shell adds is a
//! way to hand a finished PDF to Windows, because a packaged app has no browser tab to
//! open it in. The two commands below are called from `src/browser.rs` when the page
//! detects that it is running inside this shell.
//!
//! Nothing is kept: the copy opened for printing lives in the app's own local data
//! folder and is emptied on the next start and on exit.

#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::path::{Path, PathBuf};

use tauri::{AppHandle, Manager, RunEvent};

/// Sub-folder of the app's local data folder that holds the copy being printed.
const PRINT_FOLDER: &str = "print";

fn main() {
    // A helper run, not a window: see `schedule_cleanup`.
    if let Some(folder) = cleanup_request() {
        cleanup_until_gone(folder);
        return;
    }

    tauri::Builder::default()
        .setup(|app| {
            // Clear anything a previous run could not delete because the PDF viewer still
            // had the file open.
            clear_prints(&app.handle().clone());
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![show_pdf, save_pdf])
        .build(tauri::generate_context!())
        .expect("could not build the consent forms window")
        .run(|app, event| {
            if matches!(event, RunEvent::Exit | RunEvent::ExitRequested { .. }) {
                clear_prints(app);
            }
        });
}

/// Write the PDF to a private folder and open it in the PDF viewer Windows uses, where
/// the clinician prints both copies exactly as they would from a browser tab.
#[tauri::command]
fn show_pdf(app: AppHandle, data: String, name: String) -> Result<(), String> {
    let bytes = decode(&data)?;
    let folder = print_folder(&app)?;
    // Clear anything unlocked from an earlier print in this session. A copy the viewer
    // still has open cannot be deleted yet, so it stays until the cleanup helper removes
    // it — and the new copy gets its own name rather than overwriting a file in use.
    if let Ok(entries) = std::fs::read_dir(&folder) {
        for entry in entries.flatten() {
            let _ = std::fs::remove_file(entry.path());
        }
    }
    let path = unique(&folder, file_name(&name));
    std::fs::write(&path, bytes).map_err(|error| format!("could not write the PDF: {error}"))?;
    opener::open(&path).map_err(|error| format!("could not open the PDF viewer: {error}"))
}

/// Save the PDF where the clinician expects a download: their Downloads folder. The name
/// is made unique, so a second copy never overwrites the first.
#[tauri::command]
fn save_pdf(app: AppHandle, data: String, name: String) -> Result<String, String> {
    let bytes = decode(&data)?;
    let folder = app
        .path()
        .download_dir()
        .or_else(|_| app.path().document_dir())
        .map_err(|error| format!("could not find your Downloads folder: {error}"))?;
    let path = unique(&folder, file_name(&name));
    std::fs::write(&path, bytes).map_err(|error| format!("could not write the PDF: {error}"))?;
    Ok(path.display().to_string())
}

fn print_folder(app: &AppHandle) -> Result<PathBuf, String> {
    let folder = app
        .path()
        .app_local_data_dir()
        .map_err(|error| format!("could not find the app's data folder: {error}"))?
        .join(PRINT_FOLDER);
    std::fs::create_dir_all(&folder).map_err(|error| format!("could not create {folder:?}: {error}"))?;
    Ok(folder)
}

fn clear_prints(app: &AppHandle) {
    if let Ok(folder) = print_folder(app) {
        let _ = std::fs::remove_dir_all(&folder);
        if folder.exists() {
            // The PDF viewer still has the copy open. Windows will not delete a file in
            // use, so a quiet helper waits and deletes it the moment the viewer lets go:
            // a patient's details must not sit on disk after the clinician has finished.
            schedule_cleanup(&folder);
        }
    }
}

/// Start this executable again with `--cleanup <folder>`, without a window.
#[cfg(windows)]
fn schedule_cleanup(folder: &Path) {
    use std::os::windows::process::CommandExt;
    const CREATE_NO_WINDOW: u32 = 0x0800_0000;
    if let Ok(executable) = std::env::current_exe() {
        let _ = std::process::Command::new(executable)
            .arg("--cleanup")
            .arg(folder)
            .creation_flags(CREATE_NO_WINDOW)
            .spawn();
    }
}

#[cfg(not(windows))]
fn schedule_cleanup(_folder: &Path) {}

/// True when this run is the cleanup helper rather than the app.
fn cleanup_request() -> Option<PathBuf> {
    let mut arguments = std::env::args().skip(1);
    if arguments.next().as_deref() != Some("--cleanup") {
        return None;
    }
    arguments.next().map(PathBuf::from)
}

/// Delete the folder as soon as it can be deleted, then stop.
fn cleanup_until_gone(folder: PathBuf) {
    let give_up = std::time::Instant::now() + std::time::Duration::from_secs(6 * 60 * 60);
    while std::time::Instant::now() < give_up {
        if !folder.exists() {
            return;
        }
        let _ = std::fs::remove_dir_all(&folder);
        if !folder.exists() {
            return;
        }
        std::thread::sleep(std::time::Duration::from_secs(5));
    }
}

/// Accept only a plain file name: the page chooses it, and nothing may walk out of the
/// folder the shell selected.
fn file_name(name: &str) -> String {
    let base = name.rsplit(['/', '\\']).next().unwrap_or(name);
    let cleaned: String = base
        .chars()
        .map(|character| {
            if character.is_ascii_alphanumeric() || matches!(character, '-' | '_' | '.') {
                character
            } else {
                '-'
            }
        })
        .collect();
    let cleaned = cleaned.trim_matches(['-', '.']).to_string();
    if cleaned.to_ascii_lowercase().ends_with(".pdf") && cleaned.len() > 4 {
        cleaned
    } else if cleaned.is_empty() {
        "consent-form.pdf".to_owned()
    } else {
        format!("{cleaned}.pdf")
    }
}

fn unique(folder: &Path, name: String) -> PathBuf {
    let candidate = folder.join(&name);
    if !candidate.exists() {
        return candidate;
    }
    let stem = name.strip_suffix(".pdf").unwrap_or(&name).to_owned();
    for copy in 2..1000 {
        let candidate = folder.join(format!("{stem} ({copy}).pdf"));
        if !candidate.exists() {
            return candidate;
        }
    }
    folder.join(format!("{stem}-{}.pdf", std::process::id()))
}

fn decode(data: &str) -> Result<Vec<u8>, String> {
    let mut out = Vec::with_capacity(data.len() / 4 * 3);
    let mut buffer: u32 = 0;
    let mut bits = 0;
    for character in data.chars() {
        let value = match character {
            'A'..='Z' => character as u32 - 'A' as u32,
            'a'..='z' => character as u32 - 'a' as u32 + 26,
            '0'..='9' => character as u32 - '0' as u32 + 52,
            '+' => 62,
            '/' => 63,
            '=' => break,
            '\r' | '\n' | ' ' | '\t' => continue,
            other => return Err(format!("unexpected character in the PDF data: {other:?}")),
        };
        buffer = (buffer << 6) | value;
        bits += 6;
        if bits >= 8 {
            bits -= 8;
            out.push((buffer >> bits) as u8);
        }
    }
    if out.is_empty() {
        return Err("the PDF was empty".to_owned());
    }
    Ok(out)
}
