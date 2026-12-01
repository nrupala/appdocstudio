// Package greeter is a parser fixture.
//
// Copyright 2026 2351485 ALBERTA INC. — SPDX-License-Identifier: Apache-2.0
package greeter

// DefaultLocale is the fallback locale.
const DefaultLocale = "en"

// Greeter greets people in a configurable locale.
type Greeter struct {
	Locale string
}

// New builds a Greeter for the given locale.
func New(locale string) *Greeter {
	return &Greeter{Locale: locale}
}

// AddOne adds one to a number.
func AddOne(x int) int {
	return x + 1
}

// Greet returns a greeting for name.
func (g *Greeter) Greet(name string) string {
	return "Hello, " + name
}

// Farewell returns a farewell for name.
func (g *Greeter) Farewell(name string) string {
	return "Bye, " + name
}
