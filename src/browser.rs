//! Handing the finished PDF to the browser — or, inside the Windows shell, to Windows.

use js_sys::{Function, Object, Promise, Reflect};
use wasm_bindgen::closure::Closure;
use wasm_bindgen::{JsCast, JsValue};
use web_sys::{Blob, BlobPropertyBag, HtmlAnchorElement, Url};

/// Build a PDF blob from bytes.
fn pdf_blob(bytes: &[u8]) -> Option<Blob> {
    let array = js_sys::Uint8Array::from(bytes);
    let parts = js_sys::Array::new();
    parts.push(&array);
    let options = BlobPropertyBag::new();
    options.set_type("application/pdf");
    Blob::new_with_u8_array_sequence_and_options(&parts, &options).ok()
}

/// Open the filled form in a new tab, where the browser's PDF viewer prints or saves it.
pub fn open_pdf(bytes: &[u8]) -> bool {
    // The Windows shell has no tab to open: it writes the PDF where the system viewer can
    // print it. In a browser this is absent and the page is opened as before.
    if desktop("show_pdf", bytes, "consent-form.pdf") {
        return true;
    }
    let Some(window) = web_sys::window() else {
        return false;
    };
    let Some(blob) = pdf_blob(bytes) else {
        return false;
    };
    let Ok(href) = Url::create_object_url_with_blob(&blob) else {
        return false;
    };
    matches!(window.open_with_url_and_target(&href, "_blank"), Ok(Some(_)))
}

/// Save the filled form with the given file name.
pub fn save_pdf(bytes: &[u8], filename: &str) -> bool {
    if desktop("save_pdf", bytes, filename) {
        return true;
    }
    let Some(window) = web_sys::window() else {
        return false;
    };
    let Some(document) = window.document() else {
        return false;
    };
    let Some(blob) = pdf_blob(bytes) else {
        return false;
    };
    let Ok(href) = Url::create_object_url_with_blob(&blob) else {
        return false;
    };
    let Ok(element) = document.create_element("a") else {
        return false;
    };
    let Ok(anchor) = element.dyn_into::<HtmlAnchorElement>() else {
        return false;
    };
    anchor.set_href(&href);
    anchor.set_download(filename);
    anchor.set_attribute("hidden", "").ok();

    let appended = document
        .body()
        .map(|body| body.append_child(anchor.as_ref()).is_ok())
        .unwrap_or(false);
    anchor.click();
    if appended {
        if let Some(body) = document.body() {
            let _ = body.remove_child(anchor.as_ref());
        }
    }
    Url::revoke_object_url(&href).ok();
    true
}

/// Hand the PDF to the Windows shell, if the page is running inside it.
///
/// Tauri exposes its IPC as `window.__TAURI_INTERNALS__`. A plain browser does not have
/// it, so this returns false there and the caller falls back to the browser.
fn desktop(command: &str, bytes: &[u8], filename: &str) -> bool {
    let Some(window) = web_sys::window() else {
        return false;
    };
    let Ok(internals) = Reflect::get(&window, &JsValue::from_str("__TAURI_INTERNALS__")) else {
        return false;
    };
    if !internals.is_object() {
        return false;
    }
    let Ok(invoke) = Reflect::get(&internals, &JsValue::from_str("invoke")) else {
        return false;
    };
    let Ok(invoke) = invoke.dyn_into::<Function>() else {
        return false;
    };

    let arguments = Object::new();
    let _ = Reflect::set(
        &arguments,
        &JsValue::from_str("data"),
        &JsValue::from_str(&base64(bytes)),
    );
    let _ = Reflect::set(
        &arguments,
        &JsValue::from_str("name"),
        &JsValue::from_str(filename),
    );

    let Ok(answer) = invoke.call2(&internals, &JsValue::from_str(command), &arguments) else {
        return false;
    };
    // The shell answers with a promise. A failure has to be visible: a clinician who
    // believes a copy was saved and finds nothing is worse than one who is told.
    if let Ok(promise) = answer.dyn_into::<Promise>() {
        let report = Closure::wrap(Box::new(move |error: JsValue| {
            let detail = error.as_string().unwrap_or_else(|| format!("{error:?}"));
            if let Some(window) = web_sys::window() {
                let _ =
                    window.alert_with_message(&format!("Windows could not complete that: {detail}"));
            }
        }) as Box<dyn FnMut(JsValue)>);
        let _ = promise.catch(&report);
        report.forget();
    }
    true
}

/// Base64, because the bytes have to cross the shell's IPC as text.
fn base64(bytes: &[u8]) -> String {
    const TABLE: &[u8; 64] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    let mut out = String::with_capacity((bytes.len() + 2) / 3 * 4);
    for chunk in bytes.chunks(3) {
        let first = u32::from(chunk[0]);
        let second = u32::from(chunk.get(1).copied().unwrap_or(0));
        let third = u32::from(chunk.get(2).copied().unwrap_or(0));
        let triple = (first << 16) | (second << 8) | third;
        out.push(TABLE[(triple >> 18) as usize & 63] as char);
        out.push(TABLE[(triple >> 12) as usize & 63] as char);
        out.push(if chunk.len() > 1 {
            TABLE[(triple >> 6) as usize & 63] as char
        } else {
            '='
        });
        out.push(if chunk.len() > 2 {
            TABLE[triple as usize & 63] as char
        } else {
            '='
        });
    }
    out
}
