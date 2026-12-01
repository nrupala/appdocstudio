//! Greeter service used as a parser fixture.
//!
//! Copyright 2026 2351485 ALBERTA INC. — SPDX-License-Identifier: Apache-2.0

/// A greeter in a configurable locale.
pub struct Greeter {
    locale: String,
}

/// Build a greeter for the given locale.
pub fn make_greeter(locale: &str) -> Greeter {
    Greeter { locale: locale.to_string() }
}

/// Add one to a number.
fn add_one(x: i32) -> i32 {
    x + 1
}

impl Greeter {
    /// Create a greeter for a locale.
    pub fn new(locale: &str) -> Self {
        Greeter { locale: locale.to_string() }
    }

    /// Return a greeting for `name`.
    pub fn greet(&self, name: &str) -> String {
        format!("Hello, {name}")
    }
}

/// Behaviour every greeter exposes.
pub trait Greets {
    /// Return a greeting for `name`.
    fn greet(&self, name: &str) -> String;
}
