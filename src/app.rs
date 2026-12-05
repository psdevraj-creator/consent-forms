//! The single screen: choose the form, tick what was discussed, print both copies.
//!
//! The catalogue of regimens is compiled in; each form's wording, tick coordinates and PDF
//! are fetched when it is selected. By default no patient details and no signature are
//! collected — they are written by hand on the printed form. A clinician can switch the
//! details mode on; what they then type and draw stays in this page's memory.

use std::rc::Rc;

use wasm_bindgen::JsCast;
use wasm_bindgen_futures::spawn_local;
use web_sys::{CanvasRenderingContext2d, HtmlCanvasElement, HtmlInputElement, HtmlSelectElement, HtmlTextAreaElement};
use yew::prelude::*;

use crate::browser;
use crate::components::side_effects::SideEffectList;
use crate::data::{Catalogue, TherapyType};
use crate::document;
use crate::forms::{FormData, Statement};
use crate::loader::{self, Loaded};
use crate::model::{reduce, Action, AppState, Detail, Details, Stroke};

fn select_value(event: &Event) -> String {
    event
        .target_dyn_into::<HtmlSelectElement>()
        .map(|select| select.value())
        .unwrap_or_default()
}

fn textarea_value(event: &InputEvent) -> String {
    event
        .target_dyn_into::<HtmlTextAreaElement>()
        .map(|area| area.value())
        .unwrap_or_default()
}

fn input_value(event: &InputEvent) -> String {
    event
        .target_dyn_into::<HtmlInputElement>()
        .map(|input| input.value())
        .unwrap_or_default()
}

fn checked_value(event: &Event) -> bool {
    event
        .target_dyn_into::<HtmlInputElement>()
        .map(|input| input.checked())
        .unwrap_or(false)
}

/// Where a pointer event landed on the pad, as 0..1 across and down.
fn pad_point(canvas: &HtmlCanvasElement, event: &PointerEvent) -> (f32, f32) {
    let rect = canvas.get_bounding_client_rect();
    let x = (f64::from(event.client_x()) - rect.left()) / rect.width().max(1.0);
    let y = (f64::from(event.client_y()) - rect.top()) / rect.height().max(1.0);
    (x.clamp(0.0, 1.0) as f32, y.clamp(0.0, 1.0) as f32)
}

/// Draw one segment of ink, converted from 0..1 into the canvas's own pixels.
fn pad_draw(canvas: &HtmlCanvasElement, from: (f32, f32), to: (f32, f32)) {
    let Some(context) = canvas
        .get_context("2d")
        .ok()
        .flatten()
        .and_then(|object| object.dyn_into::<CanvasRenderingContext2d>().ok())
    else {
        return;
    };
    let width = canvas.width() as f32;
    let height = canvas.height() as f32;
    context.set_line_width(2.2);
    context.set_line_cap("round");
    context.set_line_join("round");
    context.set_stroke_style_str("#101828");
    context.begin_path();
    context.move_to(f64::from(from.0 * width), f64::from(from.1 * height));
    context.line_to(f64::from(to.0 * width), f64::from(to.1 * height));
    context.stroke();
}

fn pad_clear(canvas: &HtmlCanvasElement) {
    let Some(context) = canvas
        .get_context("2d")
        .ok()
        .flatten()
        .and_then(|object| object.dyn_into::<CanvasRenderingContext2d>().ok())
    else {
        return;
    };
    context.clear_rect(0.0, 0.0, f64::from(canvas.width()), f64::from(canvas.height()));
}

/// Repaint the pad from the strokes the app actually holds, so "Clear" really clears.
fn pad_redraw(canvas: &HtmlCanvasElement, strokes: &[Stroke]) {
    pad_clear(canvas);
    for stroke in strokes {
        if stroke.points.len() == 1 {
            pad_draw(canvas, stroke.points[0], stroke.points[0]);
        }
        for pair in stroke.points.windows(2) {
            pad_draw(canvas, pair[0], pair[1]);
        }
    }
}

#[component]
pub fn App() -> Html {
    let catalogue = use_memo((), |_| Catalogue::embedded().map(Rc::new));

    match &*catalogue {
        Ok(catalogue) => html! { <Workspace catalogue={catalogue.clone()} /> },
        Err(error) => html! {
            <div class="fatal">
                <h1>{"The form list could not be read"}</h1>
                <p>{format!("This build is broken, not your machine: {error}")}</p>
            </div>
        },
    }
}

#[derive(Properties, PartialEq)]
struct WorkspaceProps {
    catalogue: Rc<Catalogue>,
}

#[component]
fn Workspace(props: &WorkspaceProps) -> Html {
    let catalogue = props.catalogue.clone();
    let state = use_state(|| {
        let mut initial = AppState::default();
        let therapies = catalogue.therapies();
        if therapies.len() == 1 {
            initial.therapy = Some(therapies[0]);
        }
        initial
    });
    let purge_armed = use_state(|| false);
    let started = use_state(|| false);
    let loaded = use_state(|| None::<Rc<Loaded>>);
    let loading = use_state(|| false);
    let error = use_state(|| None::<String>);
    let notice = use_state(|| None::<String>);
    let query = use_state(String::new);

    let dispatch = {
        let state = state.clone();
        Callback::from(move |action: Action| {
            let current = Rc::new((*state).clone());
            let next = reduce(&current, action);
            state.set((*next).clone());
        })
    };

    // Fetch the selected form's data and PDF.
    {
        let template_id = state.template_id.clone();
        let loaded = loaded.clone();
        let loading = loading.clone();
        let error = error.clone();
        use_effect_with(template_id.clone(), move |id: &Option<String>| {
            let Some(id) = id.clone() else {
                loaded.set(None);
                loading.set(false);
                error.set(None);
                return;
            };
            loading.set(true);
            error.set(None);
            spawn_local(async move {
                match loader::load(&id).await {
                    Ok(result) => loaded.set(Some(Rc::new(result))),
                    Err(message) => {
                        error.set(Some(message));
                        loaded.set(None);
                    }
                }
                loading.set(false);
            });
        });
    }

    let template_id = state.template_id.clone();
    let therapy = state.therapy;
    let summary = template_id
        .as_deref()
        .and_then(|id| catalogue.form(id))
        .cloned();
    let form: Option<Rc<Loaded>> = (*loaded).clone();

    // The page follows the paper: whatever the form prints before its side-effect tables comes
    // first, and the statements printed after them come after.
    let (early_statements, late_statements) = match form.as_deref() {
        Some(loaded_form) => {
            let first_side_page = loaded_form
                .data
                .side_effects
                .iter()
                .map(|tick| tick.page)
                .min()
                .unwrap_or(u32::MAX);
            let mut early = Vec::new();
            let mut late = Vec::new();
            for statement in &loaded_form.data.statements {
                if statement.page <= first_side_page {
                    early.push(statement.clone());
                } else {
                    late.push(statement.clone());
                }
            }
            (early, late)
        }
        None => (Vec::new(), Vec::new()),
    };

    let on_purge = {
        let purge_armed = purge_armed.clone();
        let dispatch = dispatch.clone();
        Callback::from(move |_| {
            if *purge_armed {
                dispatch.emit(Action::Purge);
                purge_armed.set(false);
            } else {
                purge_armed.set(true);
            }
        })
    };

    let blank = use_state(|| false);
    let on_print = {
        let loaded = form.clone();
        let state = state.clone();
        let notice = notice.clone();
        let blank = *blank;
        Callback::from(move |_: MouseEvent| {
            let Some(form) = loaded.as_ref() else {
                return;
            };
            let built = if blank {
                document::build_blank_with_patient_copy(form)
            } else {
                document::build_with_patient_copy(form, &state)
            };
            // A two-copy PDF is always larger than the form itself; if it is not, nothing was
            // drawn. Refuse to open a blank page that looks like a printing fault.
            if !blank {
                match &built {
                    Ok(bytes) if bytes.len() <= form.pdf.len() => {
                        notice.set(Some(
                            format!(
                                "Nothing was drawn on this computer, so no PDF was opened.
                                 Please report this line: build {} · form {} · {} side effects
                                 and {} declarations selected · PDF {} bytes (form {} bytes).",
                                crate::BUILD,
                                form.data.id,
                                state.reviewed.len(),
                                state.declared.len(),
                                bytes.len(),
                                form.pdf.len()
                            ),
                        ));
                        return;
                    }
                    _ => {}
                }
            }
            match built {
                Ok(bytes) => {
                    let opened = browser::open_pdf(&bytes);
                    // Say exactly what was printed. If the counts are zero, the ticks never
                    // reached the form and the clinician can see that before handing it over.
                    let ticks = format!(
                        "{} side effects and {} declarations",
                        state.reviewed.len(),
                        state.declared.len()
                    );
                    notice.set(Some(if !opened {
                        "The browser blocked the new tab — allow pop-ups for this page, or use
                         “Save a copy to this computer instead”."
                            .to_owned()
                    } else if blank {
                        "Two blank copies are ready: the file copy, then the patient copy. Print
                         from the PDF viewer and complete every box by hand."
                            .to_owned()
                    } else if state.details_on && !(state.details.is_empty() && state.signature.is_empty()) {
                        format!(
                            "Two copies are ready with {ticks} ticked, the patient details and the
                             signature written in. The file copy comes first, then the patient copy.
                             Check both before they are filed."
                        )
                    } else {
                        format!(
                            "Two copies are ready with {ticks} ticked: the file copy, then the
                             patient copy. Print from the PDF viewer, then write the patient
                             details and signature by hand."
                        )
                    }));
                }
                Err(message) => notice.set(Some(message)),
            }
        })
    };

    let on_download = {
        let loaded = form.clone();
        let state = state.clone();
        let notice = notice.clone();
        let template_id = template_id.clone();
        let blank = *blank;
        Callback::from(move |_: MouseEvent| {
            let Some(form) = loaded.as_ref() else {
                return;
            };
            let saved_result = if blank {
                document::build_blank_with_patient_copy(form)
            } else {
                document::build_with_patient_copy(form, &state)
            };
            match saved_result {
                Ok(bytes) => {
                    let name = match (template_id.as_deref(), state.details_on) {
                        (Some(id), true) => format!(
                            "consent-{id}-{}.pdf",
                            crate::overlay::answer_code(&form.data, &state)
                        ),
                        (Some(id), false) => format!("consent-{id}.pdf"),
                        (None, _) => "consent-form.pdf".to_owned(),
                    };
                    let saved = browser::save_pdf(&bytes, &name);
                    notice.set(Some(if saved {
                        format!("{name} saved to your downloads.")
                    } else {
                        "The browser blocked the download.".to_owned()
                    }));
                }
                Err(message) => notice.set(Some(message)),
            }
        })
    };

    html! {
        <div class="app">
            <Header
                on_print={on_print.clone()}
                {on_purge}
                purge_armed={*purge_armed}
                can_print={form.is_some()}
            />

            <main class="workspace">
                <section class="editor" aria-label="Consent form setup">
                    if !*started {
                        <Intro on_start={{
                            let started = started.clone();
                            let dispatch = dispatch.clone();
                            Callback::from(move |full: bool| {
                                dispatch.emit(Action::SetDetailsOn(full));
                                started.set(true);
                            })
                        }}
                        blank={*blank}
                        on_blank={{
                            let blank = blank.clone();
                            Callback::from(move |value: bool| blank.set(value))
                        }} />
                    } else if let Some(therapy) = therapy {
                        <TreatmentBlock
                            therapy={therapy}
                            catalogue={catalogue.clone()}
                            site={state.site.clone()}
                            template_id={template_id.clone()}
                            dispatch={dispatch.clone()}
                        />

                        if template_id.is_none() {
                            <SearchPanel
                                catalogue={catalogue.clone()}
                                query={(*query).clone()}
                                on_query={{
                                    let query = query.clone();
                                    Callback::from(move |value: String| query.set(value))
                                }}
                                on_open={{
                                    let dispatch = dispatch.clone();
                                    let query = query.clone();
                                    Callback::from(move |action: Action| {
                                        dispatch.emit(action);
                                        query.set(String::new());
                                    })
                                }}
                            />
                        }

                        if *loading {
                            <section class="panel">
                                <p class="hint">{"Loading the form…"}</p>
                            </section>
                        }
                        if let Some(message) = (*error).clone() {
                            <section class="panel">
                                <p class="notice" role="alert">{message}</p>
                            </section>
                        }

                        if let Some(form) = form.as_deref() {
                            <SideEffectsBlock
                                form={form.data.clone()}
                                reviewed={state.reviewed.clone()}
                                other_notes={state.other_notes.clone()}
                                dispatch={dispatch.clone()}
                            />
                            <DeclarationsBlock
                                title={"Statements on page 1".to_string()}
                                statements={early_statements.clone()}
                                declared={state.declared.clone()}
                                dispatch={dispatch.clone()}
                            />
                            <DetailsBlock
                                form={form.data.clone()}
                                available={form.data.can_take_details()}
                                details_on={state.details_on}
                                details={state.details.clone()}
                                signature={state.signature.clone()}
                                clinician_signature={state.clinician_signature.clone()}
                                initials={state.initials.clone()}
                                can_sign={!state.reviewed.is_empty()}
                                dispatch={dispatch.clone()}
                            />
                            <DeclarationsBlock
                                title={"Statements and choices later in this form".to_string()}
                                statements={late_statements.clone()}
                                declared={state.declared.clone()}
                                dispatch={dispatch.clone()}
                            />
                            <PrintBlock
                                summary={summary.clone()}
                                side_effects_total={form.data.side_effect_count()}
                                reviewed={state.reviewed.len()}
                                declared={state.declared.len()}
                                statements={form.data.statements.len()}
                                notice={(*notice).clone()}
                                on_print={on_print.clone()}
                                on_download={on_download.clone()}
                                enabled={true}
                                blank={*blank}
                                details_on={state.details_on}
                                on_blank={{
                                    let blank = blank.clone();
                                    Callback::from(move |value: bool| blank.set(value))
                                }}
                            />
                        } else if !*loading && error.is_none() {
                            <PrintBlock
                                summary={None}
                                side_effects_total={0}
                                reviewed={0}
                                declared={0}
                                statements={0}
                                notice={(*notice).clone()}
                                on_print={on_print.clone()}
                                on_download={on_download.clone()}
                                enabled={false}
                                blank={*blank}
                                details_on={state.details_on}
                                on_blank={{
                                    let blank = blank.clone();
                                    Callback::from(move |value: bool| blank.set(value))
                                }}
                            />
                        }
                    } else {
                        <Landing
                            catalogue={catalogue.clone()}
                            dispatch={dispatch.clone()}
                            on_back={{
                                let started = started.clone();
                                Callback::from(move |_: MouseEvent| started.set(false))
                            }}
                        />
                    }
                </section>
            </main>
            <p class="print-only">
                {"This page prints nothing. Use 'Print both copies' and print from the PDF viewer."}
            </p>
            <p class="build-note">
                {format!("© 2026 Dr Dev Srinivasan · Apache-2.0 · build {}", crate::BUILD)}
            </p>
            <p class="build-note build-note-sub">
                {"Consent forms © Cancer Research UK / The Royal College of Radiologists — not covered by that licence."}
            </p>
            <p class="build-note">
                <a class="build-link" href="/consent/it/">{"For IT departments: installing on a hospital network"}</a>
            </p>
        </div>
    }
}

#[derive(Properties, PartialEq)]
pub struct GateProps {
    pub on_accept: Callback<MouseEvent>,
    pub on_cancel: Callback<MouseEvent>,
}

/// The responsibility statement shown before any patient detail can be typed.
#[component]
pub fn Gate(props: &GateProps) -> Html {
    html! {
        <div class="gate" role="alertdialog" aria-label="Accept responsibility before typing details">
            <h3 class="gate-title">{"Before you type anything about a patient"}</h3>
            <ul class="gate-list">
                <li>
                    {"These details and the signature stay in this page's memory. Nothing is
                      saved, so closing or reloading loses them."}
                </li>
                <li>
                    {"This is a simple electronic signature. There is no trusted timestamp and no
                      audit trail — the printed code is a fingerprint of these answers, not proof
                      of who signed."}
                </li>
                <li>
                    {"You are responsible for checking the printed copy before it is filed or given
                      to the patient."}
                </li>
                <li>
                    {"Your organisation's policy on identifying data, and on electronic signatures,
                      still applies. If it does not permit this, use the Basic version."}
                </li>
            </ul>
            <div class="gate-actions">
                <button type="button" class="btn btn-primary" onclick={props.on_accept.clone()}>
                    {"I accept this responsibility"}
                </button>
                <button type="button" class="btn" onclick={props.on_cancel.clone()}>
                    {"Cancel"}
                </button>
            </div>
        </div>
    }
}

#[derive(Properties, PartialEq)]
struct IntroProps {
    /// `true` when the clinician chose the version that types details and signs on screen.
    on_start: Callback<bool>,
    blank: bool,
    on_blank: Callback<bool>,
}

/// What the page is for, said plainly, before any form is chosen.
#[component]
fn Intro(props: &IntroProps) -> Html {
    let asking = use_state(|| false);

    let start_basic = {
        let on_start = props.on_start.clone();
        Callback::from(move |_: MouseEvent| on_start.emit(false))
    };

    let start_full = {
        let asking = asking.clone();
        Callback::from(move |_: MouseEvent| asking.set(true))
    };

    let on_accept = {
        let on_start = props.on_start.clone();
        let asking = asking.clone();
        Callback::from(move |_: MouseEvent| {
            asking.set(false);
            on_start.emit(true);
        })
    };

    let on_cancel = {
        let asking = asking.clone();
        Callback::from(move |_: MouseEvent| asking.set(false))
    };

    html! {
        <div class="intro">
            <h1 class="landing-title">{"Electronic consent forms for oncology"}</h1>
            <p class="landing-sub">
                {"The national UK forms — Cancer Research UK chemotherapy regimens and Royal
                  College of Radiologists radiotherapy — filled in on screen and printed. Two
                  copies every time: one for the notes, one for the patient."}
            </p>

            <p class="landing-privacy">
                {"In both versions below, nothing you enter leaves this browser."}
            </p>

            <div class="landing-cards">
                <button type="button" class="landing-card landing-card-action" onclick={start_basic}>
                    <span class="landing-card-title">{"Basic version"}</span>
                    <span class="landing-card-tag">{"The default · safest"}</span>
                    <span class="landing-card-text">
                        {"Everything is completed on screen except the patient's details and the
                          signatures. Print both copies, then write those in by hand and wet-sign
                          them."}
                    </span>
                    <span class="landing-card-go">{"Start the Basic version →"}</span>
                </button>

                <button type="button" class="landing-card landing-card-action" onclick={start_full}>
                    <span class="landing-card-title">{"Full version"}</span>
                    <span class="landing-card-tag">{"Opt-in, with your organisation's agreement"}</span>
                    <span class="landing-card-text">
                        {"The patient's details, the signatures and the initials are completed on
                          screen too, so the printed form has nothing left to fill in."}
                    </span>
                    <span class="landing-card-go">{"Continue to the responsibility statement →"}</span>
                </button>
            </div>

            if *asking {
                <Gate on_accept={on_accept} on_cancel={on_cancel} />
            }

            <div class="landing-where">
                <h2 class="landing-where-title">{"Where to get it"}</h2>
                <div class="landing-where-row">
                    <span class="landing-where-label">{"On a hospital network"}</span>
                    <span class="landing-where-text">
                        {"Ask your IT department to install it. "}
                        <a class="landing-link" href="/consent/it/">{"Notes for IT, and the download they need"}</a>
                    </span>
                </div>
                <div class="landing-where-row">
                    <span class="landing-where-label">{"Private practice or corporate"}</span>
                    <span class="landing-where-text">
                        if crate::STORE_URL.is_empty() {
                            {"The Microsoft Store listing is being prepared."}
                        } else {
                            <a class="landing-link" href={crate::STORE_URL}>{"Microsoft Store"}</a>
                        }
                    </span>
                </div>
            </div>

            <label class="blank-toggle">
                <input
                    type="checkbox"
                    checked={props.blank}
                    onchange={{
                        let on_blank = props.on_blank.clone();
                        Callback::from(move |event: Event| {
                            let checked = event
                                .target_dyn_into::<web_sys::HtmlInputElement>()
                                .map(|input| input.checked())
                                .unwrap_or(false);
                            on_blank.emit(checked);
                        })
                    }}
                />
                <span>
                    <strong>{"Print blank forms"}</strong>
                    {" — leave every box empty so the form can be completed by hand."}
                </span>
            </label>
        </div>
    }
}

#[derive(Properties, PartialEq)]
struct HeaderProps {
    on_print: Callback<MouseEvent>,
    on_purge: Callback<MouseEvent>,
    purge_armed: bool,
    can_print: bool,
}

#[component]
fn Header(props: &HeaderProps) -> Html {
    html! {
        <header class="topbar">
            <div class="brand">
                <span class="brand-mark" aria-hidden="true"></span>
                <span class="brand-name">{"Consent"}</span>
                <span class="brand-sub">{"form builder"}</span>
            </div>

            <p class="privacy">
                <span class="privacy-dot" aria-hidden="true"></span>
                {"Runs entirely on this device · nothing is stored or sent"}
            </p>

            <div class="topbar-actions">
                <button
                    type="button"
                    class={classes!("btn", "btn-ghost", props.purge_armed.then_some("btn-warn"))}
                    onclick={props.on_purge.clone()}
                >
                    {if props.purge_armed { "Clear everything?" } else { "Clear" }}
                </button>
                <button
                    type="button"
                    class="btn btn-primary"
                    onclick={props.on_print.clone()}
                    disabled={!props.can_print}
                >
                    {"Print both copies"}
                </button>
            </div>
        </header>
    }
}

#[derive(Properties, PartialEq)]
struct LandingProps {
    catalogue: Rc<Catalogue>,
    dispatch: Callback<Action>,
    on_back: Callback<MouseEvent>,
}

#[component]
fn Landing(props: &LandingProps) -> Html {
    let choice = |therapy: TherapyType, letter: &str| {
        let dispatch = props.dispatch.clone();
        let forms = props
            .catalogue
            .forms
            .iter()
            .filter(|form| form.therapy.unwrap_or(TherapyType::Sact) == therapy)
            .count();
        let onclick = Callback::from(move |_| dispatch.emit(Action::ChooseTherapy(therapy)));
        html! {
            <button type="button" class="choice" {onclick}>
                <span class="choice-letter">{letter}</span>
                <span class="choice-body">
                    <span class="choice-title">{therapy.label()}</span>
                    <span class="choice-note">{therapy.attribution()}</span>
                </span>
                <span class="choice-count">{format!("{forms} regimens")}</span>
            </button>
        }
    };

    html! {
        <div class="landing">
            <p class="step-label">{"Step 1 of 3 · choose the library"}</p>
            <h1 class="landing-title">{"Which consent are you taking?"}</h1>
            <p class="landing-sub">
                {"Pick one of the two libraries below. The side effects then load from the national
                  form for that regimen."}
            </p>
            <div class="choices">
                {choice(TherapyType::Sact, "A")}
                {choice(TherapyType::Radiotherapy, "B")}
            </div>
            <button type="button" class="back-link" onclick={props.on_back.clone()}>
                {"← Back to the start"}
            </button>
        </div>
    }
}

#[derive(Properties, PartialEq)]
struct TreatmentBlockProps {
    therapy: TherapyType,
    catalogue: Rc<Catalogue>,
    site: Option<String>,
    template_id: Option<String>,
    dispatch: Callback<Action>,
}

#[component]
fn TreatmentBlock(props: &TreatmentBlockProps) -> Html {
    let sites = props.catalogue.sites(props.therapy);
    let regimens = props
        .site
        .as_deref()
        .map(|site| props.catalogue.regimens(props.therapy, site))
        .unwrap_or_default();

    let on_site = {
        let dispatch = props.dispatch.clone();
        Callback::from(move |event: Event| {
            let value = select_value(&event);
            if !value.is_empty() {
                dispatch.emit(Action::ChooseSite(value));
            }
        })
    };

    let on_regimen = {
        let dispatch = props.dispatch.clone();
        Callback::from(move |event: Event| {
            let value = select_value(&event);
            if !value.is_empty() {
                dispatch.emit(Action::ChooseRegimen(value));
            }
        })
    };

    html! {
        <section class="panel">
            <div class="panel-head">
                <div class="panel-head-text">
                    <p class="step-label">{"Step 2 of 3 · choose the site and regimen"}</p>
                    <h2 class="panel-title">{props.therapy.label()}</h2>
                </div>
                <button
                    type="button"
                    class="back-link is-plain"
                    onclick={{
                        let dispatch = props.dispatch.clone();
                        Callback::from(move |_: MouseEvent| dispatch.emit(Action::RestartType))
                    }}
                >
                    {"Change library"}
                </button>
            </div>

            <div class="fields">
                <label class="field">
                    <span class="field-label">{"Tumour site"}</span>
                    <select class="control" onchange={on_site}>
                        <option value="" selected={props.site.is_none()}>{"Choose a site"}</option>
                        for site in &sites {
                            <option value={site.to_string()} selected={props.site.as_deref() == Some(*site)}>
                                {*site}
                            </option>
                        }
                    </select>
                </label>

                <label class="field">
                    <span class="field-label">{"Regimen"}</span>
                    <select class="control" onchange={on_regimen} disabled={regimens.is_empty()}>
                        <option value="" selected={props.template_id.is_none()}>
                            {if regimens.is_empty() {
                                "Choose a site first"
                            } else {
                                "Choose a regimen"
                            }}
                        </option>
                        for form in &regimens {
                            <option
                                value={form.id.clone()}
                                selected={props.template_id.as_deref() == Some(form.id.as_str())}
                            >
                                {form.regimen_name.clone()}
                            </option>
                        }
                    </select>
                </label>
            </div>
        </section>
    }
}

#[derive(Properties, PartialEq)]
struct SearchPanelProps {
    catalogue: Rc<Catalogue>,
    query: String,
    on_query: Callback<String>,
    on_open: Callback<Action>,
}

/// Keyword search across the catalogue, showing where each regimen is filed.
#[component]
fn SearchPanel(props: &SearchPanelProps) -> Html {
    let on_input = {
        let on_query = props.on_query.clone();
        Callback::from(move |event: InputEvent| {
            let value = event
                .target_dyn_into::<web_sys::HtmlInputElement>()
                .map(|input| input.value())
                .unwrap_or_default();
            on_query.emit(value);
        })
    };

    let needle = props.query.trim().to_lowercase();
    let tokens: Vec<&str> = needle.split_whitespace().collect();
    let matches: Vec<&crate::data::Summary> = if tokens.is_empty() {
        Vec::new()
    } else {
        props
            .catalogue
            .forms
            .iter()
            .filter(|form| {
                let haystack = format!(
                    "{} {}",
                    form.regimen_name.to_lowercase(),
                    form.tumour_site.to_lowercase()
                );
                tokens.iter().all(|token| haystack.contains(token))
            })
            .collect()
    };

    html! {
        <section class="panel">
            <div class="panel-head">
                <h2 class="panel-title">{"Search"}</h2>
                if !tokens.is_empty() {
                    <span class="tally">{format!("{} match{}", matches.len(), if matches.len() == 1 { "" } else { "es" })}</span>
                }
            </div>

            <label class="field field-wide">
                <span class="field-label">{"Drug or regimen"}</span>
                <input
                    class="control search-input"
                    type="search"
                    placeholder="e.g. capecitabine, FEC, pembrolizumab"
                    value={props.query.clone()}
                    oninput={on_input}
                    autocomplete="off"
                />
            </label>

            if !tokens.is_empty() {
                if matches.is_empty() {
                    <p class="hint">{"No regimen matches that. Try a drug name, or a tumour site such as “breast”."}</p>
                } else {
                    <ul class="search-results">
                        for form in matches.iter().take(40) {
                            <li key={form.id.clone()}>
                                <button
                                    type="button"
                                    class="search-row"
                                    onclick={{
                                        let on_open = props.on_open.clone();
                                        let site = form.tumour_site.clone();
                                        let id = form.id.clone();
                                        Callback::from(move |_| on_open.emit(Action::OpenForm {
                                            site: site.clone(),
                                            template_id: id.clone(),
                                        }))
                                    }}
                                >
                                    <span class="search-name">{form.regimen_name.clone()}</span>
                                    <span class="search-site">{format!("filed under {}", form.tumour_site)}</span>
                                </button>
                            </li>
                        }
                    </ul>
                    if matches.len() > 40 {
                        <p class="hint">{format!("Showing the first 40 of {} matches — add another word to narrow it.", matches.len())}</p>
                    }
                }
            }
        </section>
    }
}

#[derive(Properties, PartialEq)]
struct SideEffectsBlockProps {
    form: FormData,
    reviewed: std::collections::BTreeSet<usize>,
    other_notes: String,
    dispatch: Callback<Action>,
}

#[component]
fn SideEffectsBlock(props: &SideEffectsBlockProps) -> Html {
    let total = props.form.side_effect_count();
    let all_ticked = total > 0 && props.reviewed.len() >= total;

    let on_other_notes = {
        let dispatch = props.dispatch.clone();
        Callback::from(move |event: InputEvent| {
            dispatch.emit(Action::SetOtherNotes(textarea_value(&event)));
        })
    };

    html! {
        <section class="panel">
            <div class="panel-head">
                <h2 class="panel-title">{"Side effects discussed"}</h2>
                <span class="tally">
                    <strong>{props.reviewed.len()}</strong>
                    <span>{format!(" of {total} ticked")}</span>
                </span>
                <button
                    type="button"
                    class="btn btn-small"
                    aria-pressed={all_ticked.to_string()}
                    onclick={{
                        let dispatch = props.dispatch.clone();
                        Callback::from(move |_| {
                            dispatch.emit(Action::SetAllReviewed { total, ticked: !all_ticked })
                        })
                    }}
                >
                    {if all_ticked { "Clear all" } else { "Tick all" }}
                </button>
            </div>

            <SideEffectList
                groups={props.form.groups.clone()}
                reviewed={props.reviewed.clone()}
                dispatch={props.dispatch.clone()}
            />

            <label class="field field-wide">
                <span class="field-label">
                    {if props.form.has_free_text() {
                        "Anything else discussed"
                    } else {
                        "This form has no free-text area — anything extra has to be written by hand"
                    }}
                </span>
                if props.form.has_free_text() {
                    <textarea
                        class="control control-area"
                        rows="3"
                        placeholder="Other risks, questions raised, local services…"
                        value={props.other_notes.clone()}
                        oninput={on_other_notes}
                    />
                }
            </label>
        </section>
    }
}

#[derive(Properties, PartialEq)]
struct DeclarationsBlockProps {
    title: String,
    statements: Vec<Statement>,
    declared: std::collections::BTreeSet<usize>,
    dispatch: Callback<Action>,
}

#[component]
fn DeclarationsBlock(props: &DeclarationsBlockProps) -> Html {
    if props.statements.is_empty() {
        return html! {};
    }

    // The forms print a heading and then its options; the same split is used here so the list
    // reads the way the paper does.
    let mut rows: Vec<Html> = Vec::new();
    let mut heading = String::new();
    for statement in &props.statements {
        let text = statement.text.trim();
        let (prefix, rest) = match text.split_once(':') {
            Some((before, after)) if before.len() < 60 && !after.trim().is_empty() => {
                (before.trim().to_owned(), after.trim().to_owned())
            }
            _ => (String::new(), text.to_owned()),
        };
        if !prefix.is_empty() && prefix != heading {
            heading = prefix.clone();
            rows.push(html! { <li class="choice-heading">{prefix.clone()}</li> });
        }
        rows.push(html! {
            <DeclarationRow
                key={statement.index}
                index={statement.index}
                text={rest}
                checked={props.declared.contains(&statement.index)}
                dispatch={props.dispatch.clone()}
            />
        });
    }

    // Count only this block's own declarations. `declared` holds the whole form, and this
    // panel shows one part of it: reporting the whole form's total here would claim that
    // statements this panel never displayed had been confirmed.
    let confirmed = props
        .statements
        .iter()
        .filter(|statement| props.declared.contains(&statement.index))
        .count();

    html! {
        <section class="panel">
            <div class="panel-head">
                <h2 class="panel-title">{props.title.clone()}</h2>
                <span class="tally">
                    <strong>{confirmed}</strong>
                    <span>{format!(" of {} confirmed", props.statements.len())}</span>
                </span>
            </div>
            <p class="hint">
                {"Tick what applies. Each one prints in its own box on the form."}
            </p>
            <ul class="check-list">
                {for rows}
            </ul>
        </section>
    }
}

#[derive(Properties, PartialEq)]
struct DeclarationRowProps {
    index: usize,
    text: String,
    checked: bool,
    dispatch: Callback<Action>,
}

#[component]
fn DeclarationRow(props: &DeclarationRowProps) -> Html {
    let id = format!("declaration-{}", props.index);
    let on_toggle = {
        let dispatch = props.dispatch.clone();
        let index = props.index;
        Callback::from(move |_| dispatch.emit(Action::ToggleDeclaration(index)))
    };

    html! {
        <li class={classes!("row", props.checked.then_some("is-checked"))}>
            <div class="row-main">
                <input
                    type="checkbox"
                    class="row-check"
                    id={id.clone()}
                    checked={props.checked}
                    onchange={on_toggle}
                />
                <label class="row-text" for={id}>{props.text.clone()}</label>
            </div>
        </li>
    }
}

#[derive(Properties, PartialEq)]
struct PenPadProps {
    canvas_ref: NodeRef,
    width: u32,
    height: u32,
    disabled: bool,
    strokes: Vec<Stroke>,
    on_change: Callback<Vec<Stroke>>,
    on_begin: Callback<()>,
}

/// A pen pad: ink is drawn where the pointer goes, and the strokes are handed over normalised.
#[component]
fn PenPad(props: &PenPadProps) -> Html {
    // Both live in refs, not re-render state: a pointer move must see the stroke as it is *now*,
    // not as it was when this render's callbacks were built.
    let drawing = use_mut_ref(|| false);
    let strokes = use_mut_ref(Vec::<Stroke>::new);
    let disabled = props.disabled;

    {
        let canvas_ref = props.canvas_ref.clone();
        let strokes = strokes.clone();
        let committed = props.strokes.clone();
        use_effect_with(committed.clone(), move |committed: &Vec<Stroke>| {
            if let Some(canvas) = canvas_ref.cast::<HtmlCanvasElement>() {
                pad_redraw(&canvas, committed);
            }
            *strokes.borrow_mut() = committed.clone();
            || ()
        });
    }

    let on_pointer_down = {
        let canvas_ref = props.canvas_ref.clone();
        let drawing = drawing.clone();
        let strokes = strokes.clone();
        let on_begin = props.on_begin.clone();
        Callback::from(move |event: PointerEvent| {
            if disabled {
                return;
            }
            let Some(canvas) = canvas_ref.cast::<HtmlCanvasElement>() else {
                return;
            };
            let point = pad_point(&canvas, &event);
            pad_draw(&canvas, point, point);
            strokes.borrow_mut().push(Stroke {
                points: vec![point],
            });
            *drawing.borrow_mut() = true;
            on_begin.emit(());
        })
    };

    let on_pointer_move = {
        let canvas_ref = props.canvas_ref.clone();
        let drawing = drawing.clone();
        let strokes = strokes.clone();
        Callback::from(move |event: PointerEvent| {
            if !*drawing.borrow() || disabled {
                return;
            }
            let Some(canvas) = canvas_ref.cast::<HtmlCanvasElement>() else {
                return;
            };
            let point = pad_point(&canvas, &event);
            let mut held = strokes.borrow_mut();
            if let Some(last) = held.last_mut() {
                if let Some(previous) = last.points.last().copied() {
                    pad_draw(&canvas, previous, point);
                }
                last.points.push(point);
            }
        })
    };

    let on_pointer_up = {
        let drawing = drawing.clone();
        let strokes = strokes.clone();
        let on_change = props.on_change.clone();
        Callback::from(move |_event: PointerEvent| {
            if !*drawing.borrow() {
                return;
            }
            *drawing.borrow_mut() = false;
            let held = strokes.borrow().clone();
            on_change.emit(held);
        })
    };

    html! {
        <canvas
            ref={props.canvas_ref.clone()}
            class={classes!("pad", props.disabled.then_some("pad-off"))}
            width={props.width.to_string()}
            height={props.height.to_string()}
            style={format!("height:{}px", props.height)}
            onpointerdown={on_pointer_down}
            onpointermove={on_pointer_move}
            onpointerup={on_pointer_up.clone()}
            onpointerleave={on_pointer_up}
        />
    }
}

#[derive(Properties, PartialEq)]
struct DetailsBlockProps {
    form: FormData,
    available: bool,
    details_on: bool,
    details: Details,
    signature: Vec<Stroke>,
    clinician_signature: Vec<Stroke>,
    initials: Vec<Stroke>,
    can_sign: bool,
    dispatch: Callback<Action>,
}

/// The lines this form actually prints, in the order the app offers them.
fn detail_lines(form: &FormData) -> Vec<Detail> {
    let present: Vec<Detail> = form
        .fields
        .keys()
        .filter_map(|key| Detail::from_key(key))
        .collect();
    Detail::all()
        .into_iter()
        .filter(|detail| present.contains(detail))
        .collect()
}

/// The opt-in panel: type the patient's details and sign on this device.
#[component]
fn DetailsBlock(props: &DetailsBlockProps) -> Html {
    let signature_canvas = use_node_ref();
    let initials_canvas = use_node_ref();
    let clinician_canvas = use_node_ref();

    // The pads are drawn at the shape of the printed line, so what the clinician signs is what
    // prints — no stretching.
    let pad_height = |width: f32, height: f32| -> u32 {
        let ratio = if width > 1.0 { height / width } else { 0.2 };
        (520.0 * ratio.clamp(0.06, 0.6)) as u32
    };
    let patient_pad_height = props
        .form
        .signature
        .as_ref()
        .map_or(110, |box_| pad_height(box_.width, box_.height));
    let clinician_pad_height = props
        .form
        .signatures
        .iter()
        .find(|entry| entry.key == "clinician")
        .map_or(110, |entry| pad_height(entry.area.width, entry.area.height));
    // Per page session: the clinician accepts responsibility once, then the mode may be used.
    let accepted = use_state(|| false);
    let asking = use_state(|| false);

    let on_toggle = {
        let dispatch = props.dispatch.clone();
        let accepted = accepted.clone();
        let asking = asking.clone();
        Callback::from(move |event: Event| {
            if checked_value(&event) {
                if *accepted {
                    dispatch.emit(Action::SetDetailsOn(true));
                } else {
                    asking.set(true);
                }
            } else {
                dispatch.emit(Action::SetDetailsOn(false));
            }
        })
    };

    let on_accept = {
        let dispatch = props.dispatch.clone();
        let accepted = accepted.clone();
        let asking = asking.clone();
        Callback::from(move |_: MouseEvent| {
            accepted.set(true);
            asking.set(false);
            dispatch.emit(Action::SetDetailsOn(true));
        })
    };

    let on_cancel = {
        let asking = asking.clone();
        Callback::from(move |_: MouseEvent| asking.set(false))
    };

    html! {
        <section class="panel details-panel">
            <div class="panel-head">
                <h2 class="panel-title">{"Patient details and signature"}</h2>
                <label class="switch">
                    <input
                        type="checkbox"
                        checked={props.details_on && props.available}
                        disabled={!props.available}
                        onchange={on_toggle}
                    />
                    <span>{"Complete on this device"}</span>
                </label>
            </div>

            if *asking && props.available {
                <Gate on_accept={on_accept} on_cancel={on_cancel} />
            }

            if !props.available {
                <p class="hint">
                    {"Off, and not yet offered for this form: the printed position of every
                      patient line is still being checked on this form, one at a time. Nothing is
                      lost by that — the form prints with your ticks, and the patient details and
                      signature are written by hand exactly as before."}
                </p>
            } else if !props.details_on {
                <p class="hint">
                    {"Off, which is how this page normally runs: the form is printed with the
                      side-effect ticks only, and every patient detail and the signature are
                      written by hand. Nothing about the patient is held by this page."}
                </p>
            } else {
                <p class="warning" role="note">
                    {"Nothing is saved. If you close or reload this page the details and the
                      signature are lost — print or download before you leave."}
                </p>
                <div class="detail-grid">
                    {for detail_lines(&props.form).into_iter().map(|detail| {
                        let dispatch = props.dispatch.clone();
                        let value = props.details.get(detail).to_owned();
                        html! {
                            <label class="detail-field">
                                <span>{detail.label()}</span>
                                <input
                                    class="control"
                                    type="text"
                                    value={value}
                                    autocomplete="off"
                                    oninput={Callback::from(move |event: InputEvent| {
                                        dispatch.emit(Action::SetDetail(detail, input_value(&event)));
                                    })}
                                />
                            </label>
                        }
                    })}
                </div>

                <div class="pads">
                    <div class="pad-block">
                        <h3 class="pad-title">{"Patient signature"}</h3>
                        <PenPad
                            canvas_ref={signature_canvas.clone()}
                            width={520}
                            height={patient_pad_height}
                            disabled={!props.can_sign}
                            strokes={props.signature.clone()}
                            on_change={{
                                let dispatch = props.dispatch.clone();
                                Callback::from(move |strokes: Vec<Stroke>| {
                                    dispatch.emit(Action::SetSignature(strokes));
                                })
                            }}
                            on_begin={Callback::from(|_: ()| ())}
                        />
                        <button
                            type="button"
                            class="link-button"
                            onclick={{
                                let dispatch = props.dispatch.clone();
                                let canvas_ref = signature_canvas.clone();
                                Callback::from(move |_: MouseEvent| {
                                    if let Some(canvas) = canvas_ref.cast::<HtmlCanvasElement>() {
                                        pad_clear(&canvas);
                                    }
                                    dispatch.emit(Action::SetSignature(Vec::new()));
                                })
                            }}
                        >
                            {"Clear signature"}
                        </button>
                        if !props.can_sign {
                            <p class="hint">
                                {"Tick at least one side effect first: the signature is a record of
                                  that discussion, so it cannot come before it."}
                            </p>
                        }
                    </div>

                    if !props.form.initials.is_empty() {
                        <div class="pad-block pad-block-small">
                            <h3 class="pad-title">{"Patient initials"}</h3>                            <PenPad
                                canvas_ref={initials_canvas.clone()}
                                width={150}
                                height={70}
                                disabled={!props.can_sign}
                                strokes={props.initials.clone()}
                                on_change={{
                                    let dispatch = props.dispatch.clone();
                                    Callback::from(move |strokes: Vec<Stroke>| {
                                        dispatch.emit(Action::SetInitials(strokes));
                                    })
                                }}
                                on_begin={Callback::from(|_: ()| ())}
                            />
                            <button
                                type="button"
                                class="link-button"
                                onclick={{
                                    let dispatch = props.dispatch.clone();
                                    let canvas_ref = initials_canvas.clone();
                                    Callback::from(move |_: MouseEvent| {
                                        if let Some(canvas) = canvas_ref.cast::<HtmlCanvasElement>() {
                                            pad_clear(&canvas);
                                        }
                                        dispatch.emit(Action::SetInitials(Vec::new()));
                                    })
                                }}
                            >
                                {"Clear initials"}
                            </button>
                            <p class="hint">
                                {"Printed in the \"Patient initials\" box on every page that has one."}
                            </p>
                        </div>
                    }

                    if props.form.signatures.iter().any(|s| s.key == "clinician") {
                        <div class="pad-block">
                            <h3 class="pad-title">{"Your signature (health professional)"}</h3>
                            <PenPad
                                canvas_ref={clinician_canvas.clone()}
                                width={520}
                                height={clinician_pad_height}
                                disabled={!props.can_sign}
                                strokes={props.clinician_signature.clone()}
                                on_change={{
                                    let dispatch = props.dispatch.clone();
                                    Callback::from(move |strokes: Vec<Stroke>| {
                                        dispatch.emit(Action::SetClinicianSignature(strokes));
                                    })
                                }}
                                on_begin={Callback::from(|_: ()| ())}
                            />
                            <button
                                type="button"
                                class="link-button"
                                onclick={{
                                    let dispatch = props.dispatch.clone();
                                    let canvas_ref = clinician_canvas.clone();
                                    Callback::from(move |_: MouseEvent| {
                                        if let Some(canvas) = canvas_ref.cast::<HtmlCanvasElement>() {
                                            pad_clear(&canvas);
                                        }
                                        dispatch.emit(Action::SetClinicianSignature(Vec::new()));
                                    })
                                }}
                            >
                                {"Clear my signature"}
                            </button>
                            <p class="hint">
                                {"Goes in the \"Signature\" line of the health professional statement.
                                  The pad is the shape of that line, so what you draw is what prints."}
                            </p>
                        </div>
                    }
                </div>

                <p class="hint signature-note">
                    {"This is a simple electronic signature: the date, this build and a code for
                      these answers are printed under the signature. There is no trusted
                      timestamp and no audit trail, because neither is possible without a server —
                      and this page has none."}
                    if !props.signature.is_empty() || !props.initials.is_empty() {
                        {" What you drew will be written into the form."}
                    }
                </p>
            }
        </section>
    }
}

#[derive(Properties, PartialEq)]
struct PrintBlockProps {
    summary: Option<crate::data::Summary>,
    side_effects_total: usize,
    reviewed: usize,
    declared: usize,
    statements: usize,
    notice: Option<String>,
    on_print: Callback<MouseEvent>,
    on_download: Callback<MouseEvent>,
    enabled: bool,
    blank: bool,
    details_on: bool,
    on_blank: Callback<bool>,
}

#[component]
fn PrintBlock(props: &PrintBlockProps) -> Html {
    html! {
        <section class="panel">
            <div class="panel-head">
                <h2 class="panel-title">{"Print and complete"}</h2>
            </div>
            if props.details_on {
                <p class="hint">
                    {"The typed patient details and the signature are written into the form.
                      Check the printed copy before it is filed."}
                </p>
            } else {
                <p class="hint">
                    {"Patient details and the signature are left blank on purpose — they are completed
                      by hand on the printed copy."}
                </p>
            }
            if let Some(message) = &props.notice {
                <p class="notice" role="status">{message.clone()}</p>
            }
            <label class="blank-toggle">
                <input
                    type="checkbox"
                    checked={props.blank}
                    onchange={{
                        let on_blank = props.on_blank.clone();
                        Callback::from(move |event: Event| {
                            let checked = event
                                .target_dyn_into::<web_sys::HtmlInputElement>()
                                .map(|input| input.checked())
                                .unwrap_or(false);
                            on_blank.emit(checked);
                        })
                    }}
                    disabled={!props.enabled}
                />
                <span>
                    <strong>{"Blank form"}</strong>
                    {" — print it with every box empty to complete by hand."}
                </span>
            </label>
            <div class="panel-foot">
                <p class="foot-note">
                    {match &props.summary {
                        Some(form) => format!(
                            "{} · {} of {} side effects ticked · {} of {} declarations confirmed",
                            form.regimen_name,
                            props.reviewed,
                            props.side_effects_total,
                            props.declared,
                            props.statements,
                        ),
                        None => "Choose a regimen to begin.".to_owned(),
                    }}
                </p>
                <div class="foot-actions">
                    <button
                        type="button"
                        class="btn btn-primary btn-large"
                        onclick={props.on_print.clone()}
                        disabled={!props.enabled}
                    >
                        {if props.blank {
                            "Print blank copies — no ticks"
                        } else {
                            "Print both copies"
                        }}
                    </button>
                </div>
                <p class="foot-secondary">
                    <button
                        type="button"
                        class="link-button"
                        onclick={props.on_download.clone()}
                        disabled={!props.enabled}
                    >
                        {"Save a copy to this computer instead"}
                    </button>
                </p>
            </div>
        </section>
    }
}
