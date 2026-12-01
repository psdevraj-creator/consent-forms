//! Application state and the actions that change it.
//!
//! By default the state holds **no patient details and no signature**: name, date of birth,
//! NHS number, consultant and signature are completed by hand on the printed form, so the app
//! never handles identifiable data at all.
//!
//! A clinician who chooses to can switch on the details mode. When they do, what they type and
//! draw lives in this struct, in memory only, and is wiped on purge, on switching form and on
//! closing the page. Nothing is written to storage of any kind.

use std::collections::BTreeSet;
use std::rc::Rc;

use zeroize::Zeroize;

use crate::data::TherapyType;

/// One of the patient-detail lines printed on a form.
///
/// Forms differ: the RCR radiotherapy forms print one "Patient name" line, the CRUK SACT forms
/// print surname and given names separately. The panel therefore asks for exactly the lines the
/// chosen form prints, and never guesses by splitting a name.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Detail {
    Name,
    Surname,
    GivenNames,
    DateOfBirth,
    Identifier,
    NhsNumber,
    Hospital,
    Consultant,
    JobTitle,
    Requirements,
}

impl Detail {
    /// The key the bundle uses. `None` for a line the app never types.
    #[must_use]
    pub fn key(self) -> &'static str {
        match self {
            Detail::Name => "name",
            Detail::Surname => "surname",
            Detail::GivenNames => "given_names",
            Detail::DateOfBirth => "date_of_birth",
            Detail::Identifier => "identifier",
            Detail::NhsNumber => "nhs_number",
            Detail::Hospital => "hospital",
            Detail::Consultant => "consultant",
            Detail::JobTitle => "job_title",
            Detail::Requirements => "requirements",
        }
    }

    /// The line, as the form prints it.
    #[must_use]
    pub fn label(self) -> &'static str {
        match self {
            Detail::Name => "Patient name",
            Detail::Surname => "Surname",
            Detail::GivenNames => "Given names",
            Detail::DateOfBirth => "Date of birth",
            Detail::Identifier => "Patient unique identifier",
            Detail::NhsNumber => "NHS number",
            Detail::Hospital => "Name of hospital",
            Detail::Consultant => "Responsible consultant or therapeutic radiographer",
            Detail::JobTitle => "Your job title",
            Detail::Requirements => "Special requirements (transport, interpreter, assistance)",
        }
    }

    /// Every line the app can type, in the order they are offered.
    #[must_use]
    pub fn all() -> [Detail; 10] {
        [
            Detail::Name,
            Detail::Surname,
            Detail::GivenNames,
            Detail::DateOfBirth,
            Detail::Identifier,
            Detail::NhsNumber,
            Detail::Hospital,
            Detail::Consultant,
            Detail::JobTitle,
            Detail::Requirements,
        ]
    }

    /// The detail a bundle field key stands for, if it is one the app types.
    ///
    /// The two libraries name the same line differently — `dob` and `date_of_birth`, `identifier`
    /// and `nhs_number` — so both spellings are mapped here rather than in the importer.
    #[must_use]
    pub fn from_key(key: &str) -> Option<Detail> {
        Some(match key {
            "name" | "name_print" => Detail::Name,
            "surname" => Detail::Surname,
            "given_names" => Detail::GivenNames,
            "dob" | "date_of_birth" => Detail::DateOfBirth,
            "identifier" => Detail::Identifier,
            "nhs_number" => Detail::NhsNumber,
            "hospital" => Detail::Hospital,
            "consultant" => Detail::Consultant,
            "job_title" => Detail::JobTitle,
            "requirements" => Detail::Requirements,
            _ => return None,
        })
    }
}

/// Patient details typed on this device. Held in memory, then zeroed.
#[derive(Clone, Debug, Default, PartialEq)]
pub struct Details {
    /// Keyed by bundle field key, so a form only ever receives the lines it prints.
    values: std::collections::BTreeMap<String, String>,
}

impl Details {
    #[must_use]
    pub fn get(&self, detail: Detail) -> &str {
        self.values
            .get(detail.key())
            .map_or("", std::string::String::as_str)
    }

    /// The value for a bundle key, whatever spelling it uses.
    #[must_use]
    pub fn value_for(&self, key: &str) -> Option<&str> {
        let detail = Detail::from_key(key)?;
        let value = self.get(detail).trim();
        if value.is_empty() {
            None
        } else {
            Some(value)
        }
    }

    pub fn set(&mut self, detail: Detail, value: String) {
        self.values.insert(detail.key().to_owned(), value);
    }

    #[must_use]
    pub fn is_empty(&self) -> bool {
        self.values.values().all(|value| value.trim().is_empty())
    }

    /// The details typed, in key order, for the answer code.
    pub fn entries(&self) -> impl Iterator<Item = (&String, &String)> {
        self.values.iter()
    }
}

impl Drop for Details {
    fn drop(&mut self) {
        for value in self.values.values_mut() {
            value.zeroize();
        }
        self.values.clear();
    }
}

/// A pen stroke captured on the pad, normalised so the box can scale it: x and y both run
/// 0.0 to 1.0, y downwards from the top of the pad.
#[derive(Clone, Debug, Default, PartialEq)]
pub struct Stroke {
    pub points: Vec<(f32, f32)>,
}

impl Drop for Stroke {
    fn drop(&mut self) {
        for point in &mut self.points {
            point.0.zeroize();
            point.1.zeroize();
        }
    }
}

/// Everything the screen needs to know.
#[derive(Clone, Debug, Default, PartialEq)]
pub struct AppState {
    /// `None` means the landing screen is showing.
    pub therapy: Option<TherapyType>,
    pub site: Option<String>,
    pub template_id: Option<String>,
    /// Indexes into the selected form's `side_effects` that the clinician has ticked.
    pub reviewed: BTreeSet<usize>,
    /// Health professional declarations the clinician has confirmed, by statement index.
    pub declared: BTreeSet<usize>,
    /// Anything else discussed, recorded once per form.
    pub other_notes: String,
    /// Off by default. When off, nothing identifiable is ever held.
    pub details_on: bool,
    pub details: Details,
    pub signature: Vec<Stroke>,
    /// The health professional's own signature, drawn on a second pad.
    pub clinician_signature: Vec<Stroke>,
    pub initials: Vec<Stroke>,
}

/// Every way the state can change.
#[derive(Clone, Debug, PartialEq)]
pub enum Action {
    ChooseTherapy(TherapyType),
    ChooseSite(String),
    ChooseRegimen(String),
    /// Pick a site and regimen together, used by the search results.
    OpenForm { site: String, template_id: String },
    ToggleSideEffect(usize),
    /// Tick or clear every side effect at once, for the "tick all, then untick" workflow.
    SetAllReviewed { total: usize, ticked: bool },
    ToggleDeclaration(usize),
    SetOtherNotes(String),
    /// Go back from the site/regimen step to the choice of library.
    RestartType,
    /// Switch the patient-details mode on or off. Switching it off erases what was typed.
    SetDetailsOn(bool),
    SetDetail(Detail, String),
    SetSignature(Vec<Stroke>),
    SetClinicianSignature(Vec<Stroke>),
    SetInitials(Vec<Stroke>),
    Purge,
}

/// Reducer over `Rc<AppState>` so the state can be handed to child components cheaply.
pub fn reduce(state: &Rc<AppState>, action: Action) -> Rc<AppState> {
    let mut next = (**state).clone();
    match action {
        Action::ChooseTherapy(therapy) => {
            if next.therapy != Some(therapy) {
                next.therapy = Some(therapy);
                next.site = None;
                next.template_id = None;
                next.reviewed.clear();
                next.declared.clear();
                next.signature.clear();
                next.initials.clear();
            }
        }
        Action::ChooseSite(site) => {
            if next.site.as_deref() != Some(site.as_str()) {
                next.site = Some(site);
                next.template_id = None;
                next.reviewed.clear();
                next.declared.clear();
                next.signature.clear();
                next.initials.clear();
            }
        }
        Action::ChooseRegimen(id) => {
            if next.template_id.as_deref() != Some(id.as_str()) {
                next.template_id = Some(id);
                next.reviewed.clear();
                next.declared.clear();
                next.signature.clear();
                next.initials.clear();
            }
        }
        Action::OpenForm { site, template_id } => {
            next.site = Some(site);
            next.template_id = Some(template_id);
            next.reviewed.clear();
            next.declared.clear();
            next.signature.clear();
            next.initials.clear();
        }
        Action::ToggleSideEffect(index) => {
            if !next.reviewed.remove(&index) {
                next.reviewed.insert(index);
            }
        }
        Action::SetAllReviewed { total, ticked } => {
            if ticked {
                next.reviewed = (0..total).collect();
            } else {
                next.reviewed.clear();
            }
        }
        Action::ToggleDeclaration(index) => {
            if !next.declared.remove(&index) {
                next.declared.insert(index);
            }
        }
        Action::SetOtherNotes(text) => next.other_notes = text,
        Action::RestartType => {
            next.therapy = None;
            next.site = None;
            next.template_id = None;
            next.reviewed.clear();
            next.declared.clear();
            next.signature.clear();
            next.initials.clear();
        }
        Action::SetDetailsOn(on) => {
            next.details_on = on;
            if !on {
                // Turning the mode off must leave nothing behind.
                next.details = Details::default();
                next.signature.clear();
                next.initials.clear();
            }
        }
        Action::SetDetail(detail, value) => next.details.set(detail, value),
        Action::SetSignature(strokes) => next.signature = strokes,
        Action::SetClinicianSignature(strokes) => next.clinician_signature = strokes,
        Action::SetInitials(strokes) => next.initials = strokes,
        Action::Purge => return Rc::new(AppState::default()),
    }
    Rc::new(next)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn state() -> Rc<AppState> {
        Rc::new(AppState::default())
    }

    #[test]
    fn choosing_a_therapy_pins_the_landing_choice() {
        let state = reduce(&state(), Action::ChooseTherapy(TherapyType::Sact));
        assert_eq!(state.therapy, Some(TherapyType::Sact));
    }

    #[test]
    fn switching_therapy_clears_downstream_selection() {
        let mut current = reduce(&state(), Action::ChooseTherapy(TherapyType::Sact));
        current = reduce(&current, Action::ChooseSite("Breast".into()));
        current = reduce(&current, Action::ChooseRegimen("sact-breast-ec".into()));
        current = reduce(&current, Action::ToggleSideEffect(0));
        assert_eq!(current.reviewed.len(), 1);

        let switched = reduce(&current, Action::ChooseTherapy(TherapyType::Radiotherapy));
        assert_eq!(switched.therapy, Some(TherapyType::Radiotherapy));
        assert!(switched.site.is_none());
        assert!(switched.template_id.is_none());
        assert!(switched.reviewed.is_empty());
    }

    #[test]
    fn changing_site_clears_the_regimen() {
        let mut current = reduce(&state(), Action::ChooseTherapy(TherapyType::Sact));
        current = reduce(&current, Action::ChooseSite("Breast".into()));
        current = reduce(&current, Action::ChooseRegimen("sact-breast-ec".into()));
        current = reduce(&current, Action::ToggleSideEffect(0));
        let moved = reduce(&current, Action::ChooseSite("Brain/CNS".into()));
        assert!(moved.template_id.is_none());
        assert!(moved.reviewed.is_empty());
    }

    #[test]
    fn toggling_a_side_effect_flips_it_both_ways() {
        let on = reduce(&state(), Action::ToggleSideEffect(3));
        assert!(on.reviewed.contains(&3));
        let off = reduce(&on, Action::ToggleSideEffect(3));
        assert!(!off.reviewed.contains(&3));
    }

    #[test]
    fn tick_all_sets_every_index_and_clear_all_removes_them() {
        let all = reduce(
            &state(),
            Action::SetAllReviewed {
                total: 29,
                ticked: true,
            },
        );
        assert_eq!(all.reviewed.len(), 29);
        assert!(all.reviewed.contains(&28));

        let none = reduce(&all, Action::SetAllReviewed { total: 29, ticked: false });
        assert!(none.reviewed.is_empty());
    }

    #[test]
    fn declarations_are_remembered_and_cleared_with_the_form() {
        let current = reduce(&state(), Action::ToggleDeclaration(0));
        assert!(current.declared.contains(&0));

        let mut chosen = reduce(&current, Action::ChooseTherapy(TherapyType::Sact));
        chosen = reduce(&chosen, Action::ChooseSite("Breast".into()));
        assert!(chosen.declared.is_empty(), "switching form clears declarations");
    }

    #[test]
    fn purge_clears_everything() {
        let mut current = reduce(&state(), Action::ChooseTherapy(TherapyType::Sact));
        current = reduce(&current, Action::ToggleSideEffect(0));
        let purged = reduce(&current, Action::Purge);
        assert!(purged.therapy.is_none());
        assert!(purged.reviewed.is_empty());
    }

    #[test]
    fn other_notes_are_kept_and_replaced() {
        let with = reduce(&state(), Action::SetOtherNotes("Large print requested".into()));
        assert_eq!(with.other_notes, "Large print requested");
        let replaced = reduce(&with, Action::SetOtherNotes("".into()));
        assert!(replaced.other_notes.is_empty());
    }
}
