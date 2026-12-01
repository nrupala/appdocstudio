"""Parser tests — Rust and Go surface extraction (ITEM 4(d) extension).

The fixture modules under fixtures-rust-go/ are fully documented (the
tool's own tree must keep a zero documentation-health count, fixtures
included), so the undocumented cases are exercised on inline sources,
the same pattern the JS parser's trap tests use.

Copyright 2026 2351485 ALBERTA INC. — SPDX-License-Identifier: Apache-2.0
"""

import tempfile
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from appdocstudio.parser_rust import parse_rust  # noqa: E402
from appdocstudio.parser_go import parse_go  # noqa: E402
from appdocstudio.packs import build_pack  # noqa: E402
from appdocstudio.scanner import scan_project  # noqa: E402

FIXTURES = Path(__file__).resolve().parent / "fixtures"
RG_FIXTURES = Path(__file__).resolve().parent / "fixtures-rust-go"


class RustParserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        """Parse the Rust fixture module once for all tests in this class."""
        cls.mod = parse_rust((RG_FIXTURES / "sample.rs").read_text(), "sample.rs")

    def test_module_doc_from_inner_doc_comments(self):
        """The module summary comes from the fixture's leading //! doc comments."""
        self.assertIn("Greeter service", self.mod.summary or "")
        self.assertEqual(self.mod.language, "rust")

    def test_free_functions_extracted_with_docs(self):
        """Free functions are extracted with doc summaries, exported flags, parameter names, and return types read from the signature."""
        fns = {f.name: f for f in self.mod.functions}
        self.assertEqual(set(fns), {"make_greeter", "add_one"})
        self.assertIn("Build a greeter", fns["make_greeter"].summary or "")
        self.assertIn("Add one", fns["add_one"].summary or "")
        self.assertTrue(fns["make_greeter"].exported)
        self.assertFalse(fns["add_one"].exported)
        self.assertEqual(fns["make_greeter"].returns, "Greeter")
        self.assertEqual([p.name for p in fns["make_greeter"].params], ["locale"])

    def test_impl_methods_qualified_by_type(self):
        """Impl methods land under a ClassInfo named for the type, qualified Type::name, with their doc comments attached."""
        classes = {c.name: c for c in self.mod.classes}
        self.assertIn("Greeter", classes)
        methods = {m.name: m for m in classes["Greeter"].methods}
        self.assertEqual(set(methods), {"Greeter::new", "Greeter::greet"})
        self.assertIn("Create a greeter", methods["Greeter::new"].summary or "")
        self.assertIn("Return a greeting", methods["Greeter::greet"].summary or "")
        self.assertEqual(methods["Greeter::new"].kind, "method")

    def test_trait_methods_become_interface(self):
        """Trait methods land under a ClassInfo of kind interface named for the trait, with their doc comments attached."""
        classes = {c.name: c for c in self.mod.classes}
        self.assertIn("Greets", classes)
        self.assertEqual(classes["Greets"].kind, "interface")
        methods = {m.name: m for m in classes["Greets"].methods}
        self.assertIn("Greets::greet", methods)
        self.assertIn("Return a greeting", methods["Greets::greet"].summary or "")

    def test_undocumented_fn_and_method_have_no_doc(self):
        """A free fn and an impl method with no preceding doc comment parse with summary None (the health count's undocumented case)."""
        src = ("pub fn bare(x: i32) -> i32 { x }\n"
               "\n"
               "struct Thing;\n"
               "\n"
               "impl Thing {\n"
               "    pub fn quiet(&self) {}\n"
               "}\n")
        mod = parse_rust(src, "bare.rs")
        self.assertEqual([f.name for f in mod.functions], ["bare"])
        self.assertIsNone(mod.functions[0].summary)
        methods = mod.classes[0].methods
        self.assertEqual([m.name for m in methods], ["Thing::quiet"])
        self.assertIsNone(methods[0].summary)

    def test_block_doc_comment_attaches(self):
        """A /** */ block doc comment above a function becomes that function's doc."""
        src = ("/** Block-documented function.\n"
               " *\n"
               " * Second paragraph.\n"
               " */\n"
               "pub fn blocked() {}\n")
        mod = parse_rust(src, "b.rs")
        self.assertEqual(len(mod.functions), 1)
        self.assertIn("Block-documented function", mod.functions[0].summary or "")

    def test_string_and_comment_lookalikes_do_not_leak(self):
        """fn look-alikes inside string literals, raw strings, and plain comments produce no phantom functions."""
        src = ('const S: &str = "fn fake() {}";\n'
               "const R: &str = r#\"fn also_fake() {}\"#;\n"
               "// fn commented() {}\n"
               "/// Real doc.\n"
               "pub fn real() {}\n")
        mod = parse_rust(src, "trap.rs")
        self.assertEqual({f.name for f in mod.functions}, {"real"})

    def test_nested_fn_inside_body_is_not_surface(self):
        """A fn nested inside another function's body is not extracted as documented surface."""
        src = ("pub fn outer() {\n"
               "    fn inner() {}\n"
               "    inner();\n"
               "}\n")
        mod = parse_rust(src, "nested.rs")
        self.assertEqual({f.name for f in mod.functions}, {"outer"})


class GoParserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        """Parse the Go fixture module once for all tests in this class."""
        cls.mod = parse_go((RG_FIXTURES / "sample.go").read_text(), "sample.go")

    def test_package_doc_becomes_module_doc(self):
        """The comment block above the package clause becomes the module doc and summary."""
        self.assertIn("Package greeter is a parser fixture", self.mod.summary or "")
        self.assertEqual(self.mod.language, "go")

    def test_free_functions_extracted_with_docs(self):
        """Package-level functions are extracted with doc summaries, exported flags, parameter names, and result types."""
        fns = {f.name: f for f in self.mod.functions}
        self.assertEqual(set(fns), {"New", "AddOne"})
        self.assertIn("builds a Greeter", fns["New"].summary or "")
        self.assertIn("adds one", fns["AddOne"].summary or "")
        self.assertTrue(fns["New"].exported)
        self.assertEqual(fns["New"].returns, "*Greeter")
        self.assertEqual([p.name for p in fns["New"].params], ["locale"])

    def test_methods_grouped_by_receiver_type(self):
        """Methods land under a ClassInfo named for the receiver type, with their doc comments attached and method kind set."""
        classes = {c.name: c for c in self.mod.classes}
        self.assertIn("Greeter", classes)
        methods = {m.name: m for m in classes["Greeter"].methods}
        self.assertEqual(set(methods), {"Greet", "Farewell"})
        self.assertIn("Greet returns a greeting", methods["Greet"].summary or "")
        self.assertIn("Farewell returns a farewell", methods["Farewell"].summary or "")
        self.assertEqual(methods["Greet"].kind, "method")
        self.assertTrue(methods["Greet"].exported)

    def test_undocumented_func_and_method_have_no_doc(self):
        """A func and a method with no preceding doc comment parse with summary None (the health count's undocumented case), exported or not."""
        src = ("package x\n"
               "\n"
               "func bare(x int) int { return x }\n"
               "\n"
               "type Thing struct{}\n"
               "\n"
               "func (t *Thing) Quiet() {}\n")
        mod = parse_go(src, "bare.go")
        self.assertEqual([f.name for f in mod.functions], ["bare"])
        self.assertIsNone(mod.functions[0].summary)
        self.assertFalse(mod.functions[0].exported)
        methods = mod.classes[0].methods
        self.assertEqual([m.name for m in methods], ["Quiet"])
        self.assertIsNone(methods[0].summary)
        self.assertTrue(methods[0].exported)

    def test_block_doc_comment_attaches(self):
        """A /* */ block comment directly above a func becomes that func's doc."""
        src = ("package x\n\n"
               "/* Block-documented function. */\n"
               "func Blocked() {}\n")
        mod = parse_go(src, "b.go")
        self.assertEqual(len(mod.functions), 1)
        self.assertIn("Block-documented function", mod.functions[0].summary or "")

    def test_string_and_comment_lookalikes_do_not_leak(self):
        """func look-alikes inside string literals, raw strings, and comments produce no phantom functions."""
        src = ("package x\n\n"
               'var s = "func Fake() {}"\n'
               "var r = `func AlsoFake() {}`\n"
               "// func Commented() {}\n"
               "func Real() {}\n")
        mod = parse_go(src, "trap.go")
        self.assertEqual({f.name for f in mod.functions}, {"Real"})

    def test_blank_line_detaches_doc_comment(self):
        """A comment block separated from a func by a blank line is not its doc comment (Go's own convention)."""
        src = ("package x\n\n"
               "// Detached comment.\n"
               "\n"
               "func Undocumented() {}\n")
        mod = parse_go(src, "d.go")
        self.assertEqual(len(mod.functions), 1)
        self.assertIsNone(mod.functions[0].summary)


class MixedTreeScanTests(unittest.TestCase):
    def test_mixed_tree_health_counts_rust_and_go(self):
        """An end-to-end scan of a Python+Rust+Go tree parses all three modules, and the maintainers health text counts exactly the four undocumented items (a free fn and a method in each of Rust and Go; the Python fixture is fully documented)."""
        rust = ("/// Documented.\n"
                "pub fn documented() {}\n"
                "\n"
                "pub fn bare() {}\n"
                "\n"
                "struct Thing;\n"
                "\n"
                "impl Thing {\n"
                "    pub fn quiet(&self) {}\n"
                "}\n")
        go = ("package x\n"
              "\n"
              "// Documented.\n"
              "func Documented() {}\n"
              "\n"
              "func bare() {}\n"
              "\n"
              "type Thing struct{}\n"
              "\n"
              "func (t *Thing) Quiet() {}\n")
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "mixed"
            proj.mkdir()
            (proj / "greeter.py").write_text((FIXTURES / "sample.py").read_text())
            (proj / "thing.rs").write_text(rust)
            (proj / "thing.go").write_text(go)
            project = scan_project(proj)
            languages = {m.language for m in project.modules}
            self.assertEqual(languages, {"python", "rust", "go"})
            self.assertEqual(len(project.modules), 3)
            md = build_pack(project, "maintainers").to_markdown(project)
            self.assertIn("4 documented-surface items have no doc comment", md)
            self.assertIn("thing.rs::bare", md)
            self.assertIn("thing.go::bare", md)


if __name__ == "__main__":
    unittest.main()
