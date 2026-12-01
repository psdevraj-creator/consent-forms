//! Writing the clinician's ticks into the official consent form.
//!
//! The form's PDF and its coordinate file are fetched at runtime, so nothing is compiled in
//! and the library can hold every CRUK regimen.
//!
//! By default only ticks and free text are written, and patient details are left blank on
//! purpose. When the clinician switches the details mode on, the typed details, the signature
//! and the initials are written into the form's own printed lines and boxes, and a dated code
//! is printed on the statement page.

use std::collections::BTreeMap;

use lopdf::content::{Content, Operation};
use lopdf::{dictionary, Dictionary, Document, Object, ObjectId, StringFormat};
use sha2::{Digest, Sha256};

use crate::forms::{FormData, Rect};
use crate::model::AppState;
use crate::pdf::{encode_win_ansi, text_width, wrap};

/// Where the completion code is printed on the statement page, in points from the bottom left.
///
/// The band from y=43 to y=52 is clear on every RCR form — checked against each form's own text,
/// rules and panels — so the stamp never lands on the form's printing. `rt-hn-lower` prints a
/// rule at y=36.6, which the descenders clear.
const STAMP_X: f32 = 40.0;
const STAMP_Y: f32 = 46.0;
const STAMP_SIZE: f32 = 6.5;

enum Mark {
    Text {
        x: f32,
        y: f32,
        size: f32,
        text: String,
    },
    Tick {
        x: f32,
        y: f32,
        in_box: bool,
    },
    /// A pen stroke already mapped into the page's own coordinates.
    Pen {
        points: Vec<(f32, f32)>,
    },
}

/// Fill the form: ticks and free text, plus the details and signature when that mode is on.
///
/// # Errors
///
/// Returns a message when the PDF cannot be parsed or a tick points at a missing page.
pub fn fill(original: &[u8], form: &FormData, state: &AppState) -> Result<Vec<u8>, String> {
    fill_at(original, form, state, &clock::today())
}

/// Fill the form with the date of signing fixed, so the drawing can be tested without a browser.
///
/// # Errors
///
/// Returns a message when the PDF cannot be parsed or a tick points at a missing page.
pub fn fill_at(
    original: &[u8],
    form: &FormData,
    state: &AppState,
    signed_on: &str,
) -> Result<Vec<u8>, String> {
    let mut doc =
        Document::load_mem(original).map_err(|error| format!("cannot read form: {error}"))?;
    let pages = doc.get_pages();
    let mut marks: BTreeMap<u32, Vec<Mark>> = BTreeMap::new();

    for item in &form.side_effects {
        if !state.reviewed.contains(&item.index) {
            continue;
        }
        let (x, y, in_box) = form.tick_position(item);
        marks
            .entry(item.page)
            .or_default()
            .push(Mark::Tick { x, y, in_box });
    }

    for statement in &form.statements {
        if !state.declared.contains(&statement.index) {
            continue;
        }
        marks.entry(statement.page).or_default().push(Mark::Tick {
            x: statement.x,
            y: statement.y,
            in_box: true,
        });
    }

    if state.details_on {
        add_details(&mut marks, form, state, signed_on);
    }

    if !state.other_notes.trim().is_empty() {
        if let Some(area) = form.free_text.as_ref() {
            let mut baseline = area.y;
            for line in wrap(&state.other_notes, 7.6, area.width) {
                marks.entry(area.page).or_default().push(Mark::Text {
                    x: area.x + 2.0,
                    y: baseline,
                    size: 7.6,
                    text: line,
                });
                baseline -= 9.0;
            }
        }
    }

    if marks.is_empty() {
        return Ok(original.to_vec());
    }

    let font_id = doc.add_object(dictionary! {
        "Type" => "Font",
        "Subtype" => "Type1",
        "BaseFont" => "Helvetica",
        "Encoding" => "WinAnsiEncoding",
    });

    for page_number in marks.keys() {
        let Some(page_id) = pages.get(page_number).copied() else {
            return Err(format!("coordinate file refers to page {page_number}"));
        };
        ensure_font(&mut doc, page_id, font_id)?;
    }

    for (page_number, page_marks) in &marks {
        let Some(page_id) = pages.get(page_number).copied() else {
            continue;
        };
        let content = Content {
            operations: operations_for(page_marks, open_states(&doc, page_id)),
        };
        doc.add_to_page_content(page_id, content)
            .map_err(|error| format!("cannot write to page {page_number}: {error}"))?;
    }

    let mut out = Vec::new();
    doc.save_to(&mut out)
        .map_err(|error| format!("cannot serialise the form: {error}"))?;
    Ok(out)
}

/// The text to print on a given printed line, if the clinician filled the matching box.
fn detail_text(key: &str, details: &crate::model::Details, signed_on: &str) -> Option<String> {
    match key {
        "consent_date" | "clinician_date" | "patient_date" | "confirm_date" => {
            return Some(signed_on.split(' ').next().unwrap_or(signed_on).to_owned());
        }
        // The health professional's name line repeats the responsible clinician, and the patient's
        // name lines repeat the patient's name.
        "clinician_name" => return details.value_for("consultant").map(str::to_owned),
        "patient_name" | "confirm_name" => {
            if let Some(name) = details.value_for("name") {
                return Some(name.to_owned());
            }
            // SACT forms print surname and given names separately.
            let surname = details.value_for("surname").unwrap_or("");
            let given = details.value_for("given_names").unwrap_or("");
            let joined = format!("{given} {surname}").trim().to_owned();
            if joined.is_empty() {
                return None;
            }
            return Some(joined);
        }
        _ => {}
    }
    details.value_for(key).map(str::to_owned)
}

/// Map a captured pen stroke into a printed box. The stroke is normalised 0..1 with y running
/// downwards from the top of the pad; the PDF's y runs upwards from the bottom of the page.
fn pen_points(box_: &Rect, stroke: &crate::model::Stroke) -> Vec<(f32, f32)> {
    let inner_width = (box_.width - 8.0).max(1.0);
    let inner_height = (box_.height - 6.0).max(1.0);
    stroke
        .points
        .iter()
        .map(|(x, y)| {
            (
                box_.x + 4.0 + x.clamp(0.0, 1.0) * inner_width,
                box_.y + 3.0 + (1.0 - y.clamp(0.0, 1.0)) * inner_height,
            )
        })
        .collect()
}

/// A short code that stands for exactly what was ticked, typed and drawn.
///
/// It is a fingerprint of the answers, not of the finished file: the stamp would change the file
/// after hashing it. Printing the code lets two copies be matched to each other and to the
/// session that produced them.
#[must_use]
pub fn answer_code(form: &FormData, state: &AppState) -> String {
    let mut canonical = String::new();
    canonical.push_str(&form.id);
    canonical.push('\n');
    for index in &state.reviewed {
        canonical.push_str(&format!("s{index},"));
    }
    for index in &state.declared {
        canonical.push_str(&format!("d{index},"));
    }
    canonical.push_str(&state.other_notes);
    canonical.push('\n');
    for (key, value) in state.details.entries() {
        canonical.push_str(key);
        canonical.push('=');
        canonical.push_str(value.trim());
        canonical.push('\n');
    }
    for (label, strokes) in [("sig", &state.signature), ("ini", &state.initials)] {
        canonical.push_str(label);
        canonical.push(':');
        for stroke in strokes.iter() {
            canonical.push('[');
            for (x, y) in &stroke.points {
                canonical.push_str(&format!("{x:.3},{y:.3};"));
            }
            canonical.push(']');
        }
        canonical.push('\n');
    }
    let digest = Sha256::digest(canonical.as_bytes());
    digest
        .iter()
        .take(6)
        .map(|byte| format!("{byte:02x}"))
        .collect()
}

/// Draw the typed details, the signature, the initials and the completion stamp.
fn add_details(
    marks: &mut BTreeMap<u32, Vec<Mark>>,
    form: &FormData,
    state: &AppState,
    signed_on: &str,
) {
    for (key, field) in &form.fields {
        let Some(text) = detail_text(key, &state.details, signed_on) else {
            continue;
        };
        let mut size = if field.size > 0.0 { field.size } else { 9.5 };
        if field.max_width > 0.0 {
            while text_width(&text, size) > field.max_width && size > 5.0 {
                size -= 0.25;
            }
        }
        marks.entry(field.page).or_default().push(Mark::Text {
            x: field.x + 1.5,
            y: field.y,
            size,
            text,
        });
    }

    // The same two values again on every continuation page.
    for header in &form.headers {
        for (field, key) in [(header.name.as_ref(), "name"), (header.identifier.as_ref(), "identifier")]
        {
            let Some(field) = field else { continue };
            let Some(text) = detail_text(key, &state.details, signed_on) else {
                continue;
            };
            let mut size = if field.size > 0.0 { field.size } else { 9.5 };
            if field.max_width > 0.0 {
                while text_width(&text, size) > field.max_width && size > 5.0 {
                    size -= 0.25;
                }
            }
            marks.entry(header.page).or_default().push(Mark::Text {
                x: field.x + 1.5,
                y: field.y,
                size,
                text,
            });
        }
    }

    if let Some(band) = form.signature.as_ref() {
        for stroke in &state.signature {
            let points = pen_points(band, stroke);
            if points.len() > 1 {
                marks
                    .entry(band.page)
                    .or_default()
                    .push(Mark::Pen { points });
            }
        }
    }

    let stamp = form
        .stamp
        .as_ref()
        .map_or((1, STAMP_X, STAMP_Y, STAMP_SIZE), |position| {
            (position.page, position.x, position.y, position.size)
        });
    marks.entry(stamp.0).or_default().push(Mark::Text {
        x: stamp.1,
        y: stamp.2,
        size: if stamp.3 > 0.0 { stamp.3 } else { STAMP_SIZE },
        text: stamp_text(form, state, signed_on),
    });

    if !state.initials.is_empty() {
        for box_ in &form.initials {
            for stroke in &state.initials {
                let points = pen_points(box_, stroke);
                if points.len() > 1 {
                    marks
                        .entry(box_.page)
                        .or_default()
                        .push(Mark::Pen { points });
                }
            }
        }
    }

    // The clinician's signature and the patient's confirmation panel.
    for signature in &form.signatures {
        let strokes = if signature.key == "clinician" {
            &state.clinician_signature
        } else {
            &state.signature
        };
        for stroke in strokes {
            let points = pen_points(&signature.area, stroke);
            if points.len() > 1 {
                marks
                    .entry(signature.area.page)
                    .or_default()
                    .push(Mark::Pen { points });
            }
        }
    }
}

/// The line printed under the signature: when, which build, and the answer code.
fn stamp_text(form: &FormData, state: &AppState, signed_on: &str) -> String {
    format!(
        "Completed on this device {signed_on} · code {} · build {}",
        answer_code(form, state),
        crate::BUILD
    )
}

pub mod clock {
    /// Today's date and time, in the browser's own timezone.
    #[cfg(target_arch = "wasm32")]
    #[must_use]
    pub fn today() -> String {
        let date = js_sys::Date::new_0();
        format!(
            "{:02}/{:02}/{} {:02}:{:02}",
            date.get_date(),
            date.get_month() + 1,
            date.get_full_year(),
            date.get_hours(),
            date.get_minutes()
        )
    }

    /// Outside the browser there is no clock; tests pass their own date in.
    #[cfg(not(target_arch = "wasm32"))]
    #[must_use]
    pub fn today() -> String {
        "01/01/2000 00:00".to_owned()
    }
}

/// Duplicate every page, stamping the second set with a patient-copy box.
///
/// Printing the result gives the form twice: one file copy, one patient copy.
///
/// # Errors
///
/// Returns a message when the document cannot be parsed or its page tree is unusual.
pub fn with_patient_copy(source: &[u8]) -> Result<Vec<u8>, String> {
    let mut doc =
        Document::load_mem(source).map_err(|error| format!("cannot read form: {error}"))?;
    let pages: Vec<ObjectId> = doc.get_pages().values().copied().collect();
    if pages.is_empty() {
        return Err("the form has no pages".to_owned());
    }

    let pages_root = doc
        .get_object(pages[0])
        .map_err(|error| format!("cannot read page 1: {error}"))?
        .as_dict()
        .map_err(|error| format!("page 1 is not a dictionary: {error}"))?
        .get(b"Parent")
        .ok()
        .and_then(|parent| parent.as_reference().ok())
        .ok_or_else(|| "page tree has no parent".to_owned())?;

    let font_id = doc.add_object(dictionary! {
        "Type" => "Font",
        "Subtype" => "Type1",
        "BaseFont" => "Helvetica-Bold",
        "Encoding" => "WinAnsiEncoding",
    });

    let mut copies: Vec<ObjectId> = Vec::with_capacity(pages.len());
    for page_id in &pages {
        let mut page_dict = doc
            .get_object(*page_id)
            .map_err(|error| format!("cannot read a page: {error}"))?
            .as_dict()
            .map_err(|error| format!("page is not a dictionary: {error}"))?
            .clone();

        let width = media_dimension(&page_dict, 2, 595.28);
        let height = media_dimension(&page_dict, 3, 841.89);

        let banner_id = doc.add_object(banner_stream(width, height));
        let mut contents: Vec<Object> = match page_dict.get(b"Contents") {
            Ok(Object::Reference(id)) => vec![Object::Reference(*id)],
            Ok(Object::Array(items)) => items.clone(),
            _ => Vec::new(),
        };
        contents.push(Object::Reference(banner_id));
        page_dict.set("Contents", Object::Array(contents));
        page_dict.set("Parent", Object::Reference(pages_root));

        let copy_id = doc.add_object(Object::Dictionary(page_dict));
        ensure_font(&mut doc, copy_id, font_id)?;
        copies.push(copy_id);
    }

    let mut kids: Vec<Object> = pages.iter().map(|id| Object::Reference(*id)).collect();
    kids.extend(copies.iter().map(|id| Object::Reference(*id)));

    let total = kids.len() as i64;
    let pages_dict = doc
        .get_object_mut(pages_root)
        .map_err(|error| format!("cannot read the page tree: {error}"))?
        .as_dict_mut()
        .map_err(|error| format!("page tree is not a dictionary: {error}"))?;
    pages_dict.set("Kids", Object::Array(kids));
    pages_dict.set("Count", Object::Integer(total));

    let mut out = Vec::new();
    doc.save_to(&mut out)
        .map_err(|error| format!("cannot serialise the form: {error}"))?;
    Ok(out)
}

fn media_dimension(page_dict: &Dictionary, index: usize, fallback: f32) -> f32 {
    page_dict
        .get(b"MediaBox")
        .ok()
        .and_then(|object| object.as_array().ok())
        .and_then(|values| values.get(index))
        .and_then(|value| {
            value
                .as_float()
                .ok()
                .or_else(|| value.as_i64().ok().map(|number| number as f32))
        })
        .unwrap_or(fallback)
}

/// An outlined vertical stamp down the left edge reading PATIENT COPY.
///
/// It is vertical because the form has no usable top margin: on the statement pages the printed
/// "Patient unique identifier" line reaches y=819 of 842, so a horizontal banner crossed it. The
/// left margin below x=34 is empty on every page of every form.
///
/// Outline only: a filled band would use a lot of toner on every patient copy.
fn banner_stream(_width: f32, height: f32) -> lopdf::Stream {
    let box_left = 7.0;
    let box_width = 27.0;
    let label = "PATIENT COPY - FOR YOUR REFERENCE";
    let size = 10.0;
    let text_length: f32 = label
        .chars()
        .map(|character| crate::pdf::text_width(&character.to_string(), size))
        .sum::<f32>()
        * 1.06; // this page's font is Helvetica-Bold, a shade wider than the metrics
    let box_height = (text_length + 34.0).min(height - 140.0);
    let box_bottom = (height - box_height) / 2.0;
    // Rotated a quarter turn anticlockwise: the baseline runs up the page and the glyph bodies
    // sit to its left, so the baseline sits near the right edge of the box.
    let baseline_x = box_left + box_width - 9.5;
    let baseline_y = box_bottom + (box_height - text_length) / 2.0;

    let mut content = Vec::new();
    content.extend_from_slice(
        format!(
            "q\n0 g\n1.1 w\n{box_left:.2} {box_bottom:.2} {box_width:.2} {box_height:.2} re S\nQ\n\
             q\n0 g\nBT\n/Fapp {size:.2} Tf\n0 1 -1 0 {baseline_x:.2} {baseline_y:.2} Tm\n\
             ({label}) Tj\nET\nQ\n",
        )
        .as_bytes(),
    );

    lopdf::Stream::new(dictionary! {}, content)
}

fn ensure_font(doc: &mut Document, page_id: ObjectId, font_id: ObjectId) -> Result<(), String> {
    let mut resources = {
        let page = doc
            .get_object(page_id)
            .map_err(|error| format!("cannot read the page: {error}"))?;
        let page_dict = page
            .as_dict()
            .map_err(|error| format!("page is not a dictionary: {error}"))?;
        match page_dict.get(b"Resources") {
            Ok(Object::Reference(id)) => doc
                .get_object(*id)
                .map_err(|error| format!("cannot read page resources: {error}"))?
                .as_dict()
                .map_err(|error| format!("page resources are not a dictionary: {error}"))?
                .clone(),
            Ok(Object::Dictionary(dict)) => dict.clone(),
            _ => Dictionary::new(),
        }
    };

    let mut fonts = match resources.get(b"Font") {
        Ok(Object::Reference(id)) => doc
            .get_object(*id)
            .map_err(|error| format!("cannot read the font dictionary: {error}"))?
            .as_dict()
            .map_err(|error| format!("font dictionary is not a dictionary: {error}"))?
            .clone(),
        Ok(Object::Dictionary(dict)) => dict.clone(),
        _ => Dictionary::new(),
    };

    fonts.set("Fapp", Object::Reference(font_id));
    resources.set("Font", Object::Dictionary(fonts));

    let page = doc
        .get_object_mut(page_id)
        .map_err(|error| format!("cannot open the page: {error}"))?;
    let page_dict = page
        .as_dict_mut()
        .map_err(|error| format!("page is not a dictionary: {error}"))?;
    page_dict.set("Resources", Object::Dictionary(resources));
    Ok(())
}

/// How many graphics states a page leaves open (`q` minus `Q` in its existing content).
///
/// Appending drawing to a page that has left a clip open would hide it, so those states are
/// popped first — but only the ones that are really open, because popping an empty stack is an
/// error that a strict reader may answer by ignoring everything that follows.
fn open_states(doc: &Document, page_id: ObjectId) -> usize {
    let Ok(page) = doc.get_object(page_id).and_then(|object| object.as_dict()) else {
        return 0;
    };
    let contents: Vec<ObjectId> = match page.get(b"Contents") {
        Ok(Object::Reference(id)) => vec![*id],
        Ok(Object::Array(items)) => items
            .iter()
            .filter_map(|item| item.as_reference().ok())
            .collect(),
        _ => Vec::new(),
    };

    let mut opens = 0usize;
    let mut closes = 0usize;
    for id in contents {
        let Ok(stream) = doc.get_object(id).and_then(|object| object.as_stream()) else {
            continue;
        };
        let Ok(data) = stream.decompressed_content() else {
            continue;
        };
        for token in data.split(|byte| byte.is_ascii_whitespace()) {
            match token {
                b"q" => opens += 1,
                b"Q" => closes += 1,
                _ => {}
            }
        }
    }
    opens.saturating_sub(closes)
}

fn operations_for(marks: &[Mark], open_states: usize) -> Vec<Operation> {
    let mut operations: Vec<Operation> = (0..open_states)
        .map(|_| Operation::new("Q", vec![]))
        .collect();
    operations.push(Operation::new("q", vec![]));
    // Ticks are stroked paths, so the stroke colour matters; `g` alone only sets the fill and
    // an inherited pale stroke colour would leave the tick invisible.
    operations.push(Operation::new("g", vec![Object::Real(0.0)]));
    operations.push(Operation::new("G", vec![Object::Real(0.0)]));

    for mark in marks {
        match mark {
            Mark::Text {
                x,
                y,
                size,
                text,
            } => {
                operations.push(Operation::new("BT", vec![]));
                operations.push(Operation::new(
                    "Tf",
                    vec![Object::Name(b"Fapp".to_vec()), Object::Real(*size)],
                ));
                operations.push(Operation::new(
                    "Tm",
                    vec![
                        1.into(),
                        0.into(),
                        0.into(),
                        1.into(),
                        Object::Real(*x),
                        Object::Real(*y),
                    ],
                ));
                operations.push(Operation::new(
                    "Tj",
                    vec![Object::String(encode_win_ansi(text), StringFormat::Literal)],
                ));
                operations.push(Operation::new("ET", vec![]));
            }
            Mark::Pen { points } => {
                operations.push(Operation::new("w", vec![Object::Real(1.1)]));
                operations.push(Operation::new("J", vec![Object::Integer(1)]));
                operations.push(Operation::new("j", vec![Object::Integer(1)]));
                let mut it = points.iter();
                if let Some((x, y)) = it.next() {
                    operations.push(Operation::new(
                        "m",
                        vec![Object::Real(*x), Object::Real(*y)],
                    ));
                    for (x, y) in it {
                        operations.push(Operation::new(
                            "l",
                            vec![Object::Real(*x), Object::Real(*y)],
                        ));
                    }
                    operations.push(Operation::new("S", vec![]));
                }
            }
            Mark::Tick { x, y, in_box } => {
                if *in_box {
                    operations.push(Operation::new("w", vec![Object::Real(1.1)]));
                    operations.push(Operation::new(
                        "m",
                        vec![Object::Real(x - 3.0), Object::Real(y - 0.6)],
                    ));
                    operations.push(Operation::new(
                        "l",
                        vec![Object::Real(x - 0.8), Object::Real(y - 3.2)],
                    ));
                    operations.push(Operation::new(
                        "l",
                        vec![Object::Real(x + 3.6), Object::Real(y + 3.4)],
                    ));
                    operations.push(Operation::new("S", vec![]));
                } else {
                    let left = *x;
                    let bottom = *y - 2.6;
                    operations.push(Operation::new("w", vec![Object::Real(1.2)]));
                    operations.push(Operation::new(
                        "m",
                        vec![Object::Real(left), Object::Real(bottom + 2.6)],
                    ));
                    operations.push(Operation::new(
                        "l",
                        vec![Object::Real(left + 2.6), Object::Real(bottom - 0.4)],
                    ));
                    operations.push(Operation::new(
                        "l",
                        vec![Object::Real(left + 8.0), Object::Real(bottom + 6.4)],
                    ));
                    operations.push(Operation::new("S", vec![]));
                }
            }
        }
    }

    operations.push(Operation::new("Q", vec![]));
    operations
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::forms::FormData;
    use crate::model::Detail;

    /// One form to test against, read from disk so the repository does not have to carry
    /// Cancer Research UK's PDF. Run `python tools/import_all.py` first; without it these
    /// tests skip rather than fail.
    fn sample() -> Option<(Vec<u8>, FormData)> {
        let pdf = std::fs::read("sources/pdf/sact-breast-ac-docetaxel.pdf").ok()?;
        let fields =
            std::fs::read_to_string("assets/form_fields/sact-breast-ac-docetaxel.json").ok()?;
        let data = serde_json::from_str(&fields).ok()?;
        Some((pdf, data))
    }

    fn state() -> AppState {
        let mut state = AppState::default();
        state.reviewed.insert(0);
        state.reviewed.insert(1);
        state.declared.insert(0);
        state
    }

    #[test]
    fn patient_copy_keeps_the_ticks() {
        let Some((form_pdf, data)) = sample() else {
            eprintln!("sample form not imported yet - skipping");
            return;
        };
        let filled = fill(&form_pdf, &data, &state()).expect("fill with ticks");
        assert_ne!(filled, form_pdf, "the filled form must differ from the original");

        let doubled = with_patient_copy(&filled).expect("patient copy");
        let blank_doubled = with_patient_copy(&form_pdf).expect("patient copy of the blank form");
        assert_ne!(
            doubled, blank_doubled,
            "the two-copy PDF must keep the ticks: it is currently identical to a blank copy"
        );
    }

    #[test]
    fn blank_form_is_the_printed_form_untouched() {        let Some((form_pdf, data)) = sample() else {
            eprintln!("sample form not imported yet - skipping");
            return;
        };
        let blank = fill(&form_pdf, &data, &AppState::default()).expect("blank fill");
        assert_eq!(
            blank, form_pdf,
            "a blank print must be the original form, byte for byte"
        );
    }

    #[test]
    fn blank_print_still_produces_two_copies() {
        let Some((form_pdf, data)) = sample() else {
            eprintln!("sample form not imported yet - skipping");
            return;
        };
        let blank = fill(&form_pdf, &data, &AppState::default()).expect("blank fill");
        let two = with_patient_copy(&blank).expect("patient copy");

        let original = Document::load_mem(&form_pdf).expect("read original");
        let doubled = Document::load_mem(&two).expect("read doubled");
        assert_eq!(
            doubled.get_pages().len(),
            original.get_pages().len() * 2,
            "the blank print must still be a file copy plus a patient copy"
        );
    }

    #[test]
    #[ignore = "dev tool: writes target/proofs/*.pdf so every tick can be checked on screen"]
    fn write_all_proofs() {
        let forms_dir = std::path::Path::new("forms");
        let out_dir = std::path::Path::new("target/proofs");
        std::fs::create_dir_all(out_dir).expect("create proofs dir");

        let mut written = 0usize;
        let mut failed: Vec<String> = Vec::new();

        for entry in std::fs::read_dir(forms_dir).expect("read forms dir") {
            let path = entry.expect("dir entry").path();
            if path.extension().and_then(|value| value.to_str()) != Some("json") {
                continue;
            }
            let id = path
                .file_stem()
                .map(|value| value.to_string_lossy().to_string())
                .unwrap_or_default();
            let Ok(json) = std::fs::read_to_string(&path) else {
                continue;
            };
            let Ok(data) = serde_json::from_str::<FormData>(&json) else {
                failed.push(format!("{id}: unreadable bundle"));
                continue;
            };
            let Ok(pdf) = std::fs::read(forms_dir.join(format!("{id}.pdf"))) else {
                failed.push(format!("{id}: missing PDF"));
                continue;
            };

            let mut state = AppState::default();
            state.reviewed = (0..data.side_effect_count()).collect();
            state.declared = (0..data.statements.len()).collect();

            match fill(&pdf, &data, &state) {
                Ok(filled) => {
                    std::fs::write(out_dir.join(format!("{id}.pdf")), filled).expect("write proof");
                    written += 1;
                }
                Err(error) => failed.push(format!("{id}: {error}")),
            }
        }

        println!("proofs written: {written}");
        for problem in &failed {
            println!("FAILED {problem}");
        }
    }

    #[test]
    #[ignore = "dev tool: writes target/proofs-two/*.pdf for the radiotherapy forms"]
    fn write_two_copy_proofs() {
        let forms_dir = std::path::Path::new("forms");
        let out_dir = std::path::Path::new("target/proofs-two");
        std::fs::create_dir_all(out_dir).expect("create proofs dir");

        let mut written = 0usize;
        for entry in std::fs::read_dir(forms_dir).expect("read forms dir") {
            let path = entry.expect("dir entry").path();
            if path.extension().and_then(|value| value.to_str()) != Some("json") {
                continue;
            }
            let id = path
                .file_stem()
                .map(|value| value.to_string_lossy().to_string())
                .unwrap_or_default();
            if !id.starts_with("rt-") {
                continue;
            }
            let Ok(json) = std::fs::read_to_string(&path) else {
                continue;
            };
            let Ok(data) = serde_json::from_str::<FormData>(&json) else {
                continue;
            };
            let Ok(pdf) = std::fs::read(forms_dir.join(format!("{id}.pdf"))) else {
                continue;
            };

            let mut state = AppState::default();
            state.reviewed = (0..data.side_effect_count()).collect();
            state.declared = (0..data.statements.len()).collect();

            if let Ok(filled) = fill(&pdf, &data, &state) {
                if let Ok(two) = with_patient_copy(&filled) {
                    std::fs::write(out_dir.join(format!("{id}.pdf")), two).expect("write proof");
                    written += 1;
                }
            }
        }
        println!("two-copy proofs written: {written}");
    }

    #[test]
    fn filling_keeps_the_page_count() {
        let Some((form_pdf, data)) = sample() else {
            eprintln!("sample form not imported yet - skipping");
            return;
        };
        let filled = fill(&form_pdf, &data, &state()).expect("fill");
        assert!(filled.starts_with(b"%PDF"));
        assert_eq!(
            Document::load_mem(&filled).expect("parse").get_pages().len(),
            Document::load_mem(&form_pdf).expect("parse").get_pages().len()
        );
    }

    #[test]
    fn nothing_ticked_changes_nothing() {
        let Some((form_pdf, data)) = sample() else {
            eprintln!("sample form not imported yet - skipping");
            return;
        };
        let filled = fill(&form_pdf, &data, &AppState::default()).expect("fill");
        assert_eq!(filled.len(), form_pdf.len());
    }

    #[test]
    fn patient_copy_doubles_the_pages_with_one_banner_each() {
        let Some((form_pdf, data)) = sample() else {
            eprintln!("sample form not imported yet - skipping");
            return;
        };
        let single = fill(&form_pdf, &data, &state()).expect("single");
        let dual = with_patient_copy(&single).expect("dual");
        let pages = Document::load_mem(&single).expect("parse").get_pages().len() as u32;
        let doc = Document::load_mem(&dual).expect("parse");
        assert_eq!(doc.get_pages().len() as u32, pages * 2);

        let first: Vec<u32> = (1..=pages).collect();
        let second: Vec<u32> = ((pages + 1)..=(pages * 2)).collect();
        assert!(!doc
            .extract_text(&first)
            .unwrap_or_default()
            .contains("PATIENT COPY"));
        assert!(
            doc.extract_text(&second)
                .unwrap_or_default()
                .matches("PATIENT COPY")
                .count() as u32
                >= pages
        );
    }

    /// The radiotherapy sample, used for the signed path because its patient block and
    /// initials boxes are the ones this build was proven against.
    fn rt_sample() -> Option<(Vec<u8>, FormData)> {
        let pdf = std::fs::read("forms/rt-anal.pdf").ok()?;
        let json = std::fs::read_to_string("forms/rt-anal.json").ok()?;
        let data: FormData = serde_json::from_str(&json).ok()?;
        Some((pdf, data))
    }

    fn signed_state() -> AppState {
        let mut state = AppState::default();
        state.reviewed = (0..3).collect();
        state.details_on = true;
        for (detail, value) in [
            (Detail::Name, "Mrs Example Patient"),
            (Detail::DateOfBirth, "01/01/1970"),
            (Detail::Identifier, "123 456 7890"),
            (Detail::Hospital, "St Elsewhere's Hospital"),
            (Detail::Consultant, "Dr A Consultant"),
            (Detail::JobTitle, "Consultant Clinical Oncologist"),
            (Detail::Requirements, "Interpreter - Polish"),
        ] {
            state.details.set(detail, value.to_owned());
        }
        state.signature = vec![crate::model::Stroke {
            points: vec![(0.1, 0.6), (0.4, 0.3), (0.7, 0.7), (0.95, 0.4)],
        }];
        state.initials = vec![crate::model::Stroke {
            points: vec![(0.2, 0.2), (0.5, 0.8), (0.8, 0.2)],
        }];
        state.clinician_signature = vec![crate::model::Stroke {
            points: vec![(0.15, 0.35), (0.45, 0.65), (0.7, 0.3), (0.9, 0.55)],
        }];
        state
    }

    const SIGNED_ON: &str = "01/12/2026 09:30";

    #[test]
    fn details_are_written_onto_the_printed_lines() {
        let Some((form_pdf, data)) = rt_sample() else {
            eprintln!("radiotherapy sample not imported yet - skipping");
            return;
        };
        let signed = fill_at(&form_pdf, &data, &signed_state(), SIGNED_ON).expect("signed fill");
        let doc = Document::load_mem(&signed).expect("parse");
        let first = doc.extract_text(&[1]).unwrap_or_default();
        for value in [
            "Mrs Example Patient",
            "01/01/1970",
            "123 456 7890",
            "St Elsewhere's Hospital",
            "Dr A Consultant",
            "Interpreter - Polish",
        ] {
            assert!(first.contains(value), "page 1 is missing {value:?}");
        }
    }

    #[test]
    #[ignore = "dev tool: writes target/proofs/rt-anal-signed.pdf so the signed copy can be looked at"]
    fn write_signed_proof() {
        let Some((form_pdf, data)) = rt_sample() else {
            eprintln!("radiotherapy sample not imported yet - skipping");
            return;
        };
        let out_dir = std::path::Path::new("target/signed");
        std::fs::create_dir_all(out_dir).expect("create signed dir");
        let state = signed_state();
        let filled = fill_at(&form_pdf, &data, &state, SIGNED_ON).expect("signed fill");
        let two = with_patient_copy(&filled).expect("patient copy");
        std::fs::write(out_dir.join("rt-anal-signed.pdf"), two).expect("write proof");
        println!("signed two-copy proof written");
    }

    #[test]
    fn every_bundle_parses_as_form_data() {
        let Ok(entries) = std::fs::read_dir("forms") else {
            eprintln!("no bundles yet - skipping");
            return;
        };
        let mut checked = 0usize;
        let mut broken: Vec<String> = Vec::new();
        for entry in entries {
            let path = entry.expect("dir entry").path();
            if path.extension().and_then(|value| value.to_str()) != Some("json") {
                continue;
            }
            let Ok(text) = std::fs::read_to_string(&path) else {
                continue;
            };
            match serde_json::from_str::<FormData>(&text) {
                Ok(_) => checked += 1,
                Err(error) => broken.push(format!(
                    "{}: {error}",
                    path.file_name().unwrap_or_default().to_string_lossy()
                )),
            }
        }
        assert!(
            broken.is_empty(),
            "{} of {checked} bundles do not match the app's schema: {:?}",
            broken.len(),
            &broken[..broken.len().min(5)]
        );
        assert!(checked > 0, "no bundles were parsed at all");
    }

    #[test]
    fn every_bundle_parses_as_form_data_after_the_import() {
        // Same check, named for what it protects: an importer change must not ship a bundle the
        // app cannot read.
        every_bundle_parses_as_form_data();
    }

    #[test]
    #[ignore = "dev tool: writes target/signed/<id>.pdf for every radiotherapy form, to be looked at"]
    fn write_signed_proofs() {
        let out_dir = std::path::Path::new("target/signed");
        std::fs::create_dir_all(out_dir).expect("create signed dir");
        let mut written = 0usize;
        for entry in std::fs::read_dir("forms").expect("read forms dir") {
            let path = entry.expect("dir entry").path();
            if path.extension().and_then(|value| value.to_str()) != Some("json") {
                continue;
            }
            let id = path
                .file_stem()
                .map(|value| value.to_string_lossy().to_string())
                .unwrap_or_default();
            if !id.starts_with("rt-") {
                continue;
            }
            let Ok(json) = std::fs::read_to_string(&path) else {
                continue;
            };
            let Ok(data) = serde_json::from_str::<FormData>(&json) else {
                continue;
            };
            let Ok(pdf) = std::fs::read(path.with_extension("pdf")) else {
                continue;
            };
            if !data.can_take_details() {
                continue;
            }

            let mut state = signed_state();
            state.reviewed = (0..data.side_effect_count()).collect();
            state.declared = (0..data.statements.len()).collect();
            if let Ok(filled) = fill_at(&pdf, &data, &state, SIGNED_ON) {
                if let Ok(two) = with_patient_copy(&filled) {
                    std::fs::write(out_dir.join(format!("{id}.pdf")), two).expect("write proof");
                    written += 1;
                }
            }
        }
        println!("signed proofs written: {written}");
    }

    #[test]
    fn the_stamp_records_the_date_the_build_and_the_answer_code() {
        let Some((form_pdf, data)) = rt_sample() else {
            eprintln!("radiotherapy sample not imported yet - skipping");
            return;
        };
        let state = signed_state();
        let code = answer_code(&data, &state);
        assert_eq!(code.len(), 12, "the code is twelve hex characters");
        assert!(code.chars().all(|c| c.is_ascii_hexdigit()));

        let signed = fill_at(&form_pdf, &data, &state, SIGNED_ON).expect("signed fill");
        let doc = Document::load_mem(&signed).expect("parse");
        let statement_page = data.signature.as_ref().expect("signature band").page;
        let text = doc.extract_text(&[statement_page]).unwrap_or_default();
        assert!(text.contains(SIGNED_ON), "the stamp must carry the date");
        assert!(text.contains(&code), "the stamp must carry the answer code");
        assert!(text.contains(crate::BUILD), "the stamp must carry the build");
    }

    #[test]
    fn the_answer_code_follows_the_answers() {
        let Some((_, data)) = rt_sample() else {
            eprintln!("radiotherapy sample not imported yet - skipping");
            return;
        };
        let base = signed_state();
        let again = signed_state();
        assert_eq!(
            answer_code(&data, &base),
            answer_code(&data, &again),
            "the same answers must give the same code"
        );

        let mut changed = signed_state();
        changed.details.set(Detail::Name, "Mrs Another Patient".to_owned());
        assert_ne!(answer_code(&data, &base), answer_code(&data, &changed));

        let mut reticked = signed_state();
        reticked.reviewed.insert(9);
        assert_ne!(answer_code(&data, &base), answer_code(&data, &reticked));
    }

    #[test]
    fn details_off_still_prints_the_form_untouched() {
        let Some((form_pdf, data)) = rt_sample() else {
            eprintln!("radiotherapy sample not imported yet - skipping");
            return;
        };
        let mut state = signed_state();
        state.details_on = false;
        let filled = fill_at(&form_pdf, &data, &state, SIGNED_ON).expect("fill");
        assert!(
            !Document::load_mem(&filled)
                .expect("parse")
                .extract_text(&[1])
                .unwrap_or_default()
                .contains("Mrs Example Patient"),
            "with the mode off nothing about the patient may be printed"
        );
    }
}
