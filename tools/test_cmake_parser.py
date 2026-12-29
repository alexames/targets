"""
Unit tests for the CMake parser module.
"""

import itertools
import tempfile
import unittest
from pathlib import Path, PurePosixPath

from cmake_parser import (
    ALWAYS,
    _project_in,
    add_project_settings,
    evaluate,
    parse_condition,
    parse_genrule,
    project_of,
    Token,
    Statement,
    CppBinary,
    CppLibrary,
    FlatbuffersCppTarget,
    CMakeScript,
    CMakeTokenizer,
    CMakeParser,
    CMakeParseError,
    tokenize,
    parse,
    parse_arguments,
    parse_targets,
    parse_cpp_target,
    parse_flatbuffer_cpp_library,
    read_as_spelled,
    resolve_list_directory,
    strip_quotes,
)


class TestStripQuotes(unittest.TestCase):
    """Tests for the strip_quotes utility function."""

    def test_removes_double_quotes(self):
        self.assertEqual(strip_quotes('"hello"'), "hello")

    def test_preserves_unquoted_string(self):
        self.assertEqual(strip_quotes("hello"), "hello")

    def test_empty_quoted_string(self):
        self.assertEqual(strip_quotes('""'), "")

    def test_empty_string(self):
        self.assertEqual(strip_quotes(""), "")

    def test_only_opening_quote(self):
        # If only one quote, should not strip
        self.assertEqual(strip_quotes('"hello'), '"hello')

    def test_only_closing_quote(self):
        self.assertEqual(strip_quotes('hello"'), 'hello"')

    def test_path_with_quotes(self):
        self.assertEqual(strip_quotes('"src/main.cpp"'), "src/main.cpp")

    def test_unwraps_a_bracket_argument(self):
        self.assertEqual(strip_quotes("[[a b.cpp]]"), "a b.cpp")

    def test_unwraps_a_bracket_argument_with_an_equals_run(self):
        self.assertEqual(strip_quotes('[==[ say "hi ]] ]==]'), ' say "hi ]] ')

    def test_drops_the_newline_after_a_bracket_opening(self):
        """CMake drops that one newline from the bracket's content."""
        self.assertEqual(strip_quotes("[[\na.cpp\n]]"), "a.cpp\n")

    def test_keeps_a_bracket_argument_content_literal(self):
        self.assertEqual(strip_quotes('[["a.cpp"]]'), '"a.cpp"')

    def test_preserves_brackets_whose_runs_differ(self):
        self.assertEqual(strip_quotes("[=[a]]"), "[=[a]]")


class TestCMakeTokenizer(unittest.TestCase):
    """Tests for the CMakeTokenizer class."""

    def test_empty_input(self):
        tokens = tokenize("")
        self.assertEqual(tokens, [])

    def test_whitespace_only(self):
        tokens = tokenize("   \t\n  \n")
        self.assertEqual(tokens, [])

    def test_simple_identifier(self):
        tokens = tokenize("cmake_minimum_required")
        self.assertEqual(len(tokens), 1)
        self.assertEqual(tokens[0].value, "cmake_minimum_required")
        self.assertEqual(tokens[0].line, 0)
        self.assertEqual(tokens[0].column, 0)

    def test_parentheses(self):
        tokens = tokenize("foo()")
        self.assertEqual(len(tokens), 3)
        self.assertEqual(tokens[0].value, "foo")
        self.assertEqual(tokens[1].value, "(")
        self.assertEqual(tokens[2].value, ")")

    def test_quoted_string(self):
        tokens = tokenize('"hello world"')
        self.assertEqual(len(tokens), 1)
        self.assertEqual(tokens[0].value, '"hello world"')

    def test_quoted_string_with_path(self):
        tokens = tokenize('"src/main.cpp"')
        self.assertEqual(len(tokens), 1)
        self.assertEqual(tokens[0].value, '"src/main.cpp"')

    def test_comment(self):
        tokens = tokenize("# this is a comment\nfoo")
        self.assertEqual(len(tokens), 2)
        self.assertEqual(tokens[0].value, "# this is a comment")
        self.assertEqual(tokens[1].value, "foo")
        self.assertEqual(tokens[1].line, 1)

    def test_variable_reference(self):
        tokens = tokenize("${CMAKE_SOURCE_DIR}")
        self.assertEqual(len(tokens), 1)
        self.assertEqual(tokens[0].value, "${CMAKE_SOURCE_DIR}")

    def test_variable_in_context(self):
        tokens = tokenize('set(VAR ${VALUE})')
        values = [t.value for t in tokens]
        self.assertIn("set", values)
        self.assertIn("(", values)
        self.assertIn("VAR", values)
        self.assertIn(")", values)

    def test_line_tracking(self):
        tokens = tokenize("foo\nbar\nbaz")
        self.assertEqual(tokens[0].line, 0)
        self.assertEqual(tokens[1].line, 1)
        self.assertEqual(tokens[2].line, 2)

    def test_column_tracking(self):
        tokens = tokenize("foo bar")
        self.assertEqual(tokens[0].column, 0)
        self.assertEqual(tokens[1].column, 4)

    def test_identifiers_with_special_chars(self):
        tokens = tokenize("My-Project_Name::target")
        self.assertEqual(len(tokens), 1)
        self.assertEqual(tokens[0].value, "My-Project_Name::target")

    def test_multiple_statements(self):
        content = """
        cmake_minimum_required(VERSION 3.20)
        project(MyProject)
        """
        tokens = tokenize(content)
        values = [t.value for t in tokens]
        self.assertIn("cmake_minimum_required", values)
        self.assertIn("VERSION", values)
        self.assertIn("3.20", values)
        self.assertIn("project", values)
        self.assertIn("MyProject", values)

    def test_inline_comment(self):
        tokens = tokenize("foo # comment\nbar")
        values = [t.value for t in tokens]
        self.assertEqual(values[0], "foo")
        self.assertEqual(values[1], "# comment")
        self.assertEqual(values[2], "bar")


class TestUnquotedArgument(unittest.TestCase):
    """An unquoted argument is one token, whatever runs of text it joins.

    Each case is a form CMake's grammar reads as a single argument. A tokenizer
    that split one would hand a consumer fragments, which a file-list check
    then looks for on disk and deletes.
    """

    def values(self, contents):
        return [t.value for t in tokenize(contents)]

    def test_a_variable_reference_continues_the_argument(self):
        tokens = tokenize("a Src/${X} b")
        self.assertEqual([(t.value, t.column) for t in tokens],
                         [("a", 0), ("Src/${X}", 2), ("b", 11)])

    def test_text_after_a_variable_reference_continues_the_argument(self):
        self.assertEqual(self.values("${CMAKE_CURRENT_LIST_DIR}/Include"),
                         ["${CMAKE_CURRENT_LIST_DIR}/Include"])

    def test_a_reference_between_text_is_one_argument(self):
        self.assertEqual(self.values("Gen/${NAME}.cpp"), ["Gen/${NAME}.cpp"])

    def test_adjacent_references_are_one_argument(self):
        self.assertEqual(self.values("${A}::${B}"), ["${A}::${B}"])

    def test_a_generator_expression_continues_the_argument(self):
        self.assertEqual(
            self.values("$<TARGET_FILE_DIR:Editor>/assets x"),
            ["$<TARGET_FILE_DIR:Editor>/assets", "x"])

    def test_an_escape_sequence_continues_the_argument(self):
        self.assertEqual(self.values(r"a\ b c\;d"), [r"a\ b", r"c\;d"])

    def test_a_legacy_quoted_segment_continues_the_argument(self):
        self.assertEqual(self.values('-DNAME="a b" next'),
                         ['-DNAME="a b"', 'next'])

    def test_a_quote_that_does_not_close_on_its_line_opens_a_string(self):
        tokens = tokenize('x"open\nmore" y')
        self.assertEqual([(t.value, t.line, t.column) for t in tokens],
                         [('x', 0, 0), ('"open\nmore"', 0, 1), ('y', 1, 6)])

    def test_a_segment_holding_a_terminator_opens_a_string(self):
        for terminator in ('(', ')', '#'):
            with self.subTest(terminator=terminator):
                tokens = tokenize(f'a"b{terminator}c" d')
                self.assertEqual(
                    [(t.value, t.column) for t in tokens],
                    [('a', 0), (f'"b{terminator}c"', 1), ('d', 7)])

    def test_a_make_style_reference_continues_the_argument(self):
        self.assertEqual(self.values("$(MAKE)x y"), ["$(MAKE)x", "y"])

    def test_a_make_style_reference_continues_a_legacy_segment(self):
        self.assertEqual(self.values('-DX="$(FOO)" y'), ['-DX="$(FOO)"', 'y'])

    def test_a_backslash_ending_a_line_raises(self):
        """CMake's lexer rejects it outside a quoted argument."""
        for contents in ("a\\\nb", "a\\"):
            with self.subTest(contents=contents):
                with self.assertRaises(CMakeParseError):
                    tokenize(contents)

    def test_a_backslash_ending_a_line_in_a_legacy_segment_opens_a_string(self):
        """The segment cannot close on its line, so its quote opens a quoted
        argument, which a backslash-newline continues."""
        tokens = tokenize('a"b\\\nc" d')
        self.assertEqual([(t.value, t.line, t.column) for t in tokens],
                         [("a", 0, 0), ('"b\\\nc"', 0, 1), ("d", 1, 3)])

    def test_whitespace_and_parentheses_still_end_the_argument(self):
        self.assertEqual(self.values("f(a${X} b${Y})"),
                         ["f", "(", "a${X}", "b${Y}", ")"])

    def test_whitespace_inside_a_reference_ends_the_argument(self):
        """CMake's lexer knows no references, so it splits one here too."""
        self.assertEqual(self.values("x $<IF:1,a b> y"),
                         ["x", "$<IF:1,a", "b>", "y"])

    def test_a_hash_still_ends_the_argument(self):
        self.assertEqual(self.values("a#b"), ["a", "#b"])


class TestTokenPosition(unittest.TestCase):
    """A token reports where its first character is, as a splice needs."""

    def test_a_token_spanning_lines_reports_its_first_line(self):
        tokens = tokenize('x "first\nsecond" y')
        self.assertEqual([(t.value, t.line, t.column) for t in tokens],
                         [("x", 0, 0), ('"first\nsecond"', 0, 2),
                          ("y", 1, 8)])

    def test_a_continued_string_counts_its_newline(self):
        tokens = tokenize('"a\\\nb" next')
        self.assertEqual(tokens[1].value, "next")
        self.assertEqual((tokens[1].line, tokens[1].column), (1, 3))

    def test_a_token_after_a_legacy_segment_reports_its_column(self):
        tokens = tokenize('-DX="a b" y')
        self.assertEqual([(t.value, t.line, t.column) for t in tokens],
                         [('-DX="a b"', 0, 0), ("y", 0, 10)])


class TestBracketForms(unittest.TestCase):
    """A bracket argument or bracket comment is one token, whatever it holds.

    Nothing inside a bracket is script. A tokenizer that read it as script
    would split a bracket argument into fragments a file-list check deletes,
    and parse a commented-out target as a real one.
    """

    def values(self, contents):
        return [t.value for t in tokenize(contents)]

    def test_a_bracket_argument_holding_a_space_is_one_token(self):
        self.assertEqual(self.values('[[a b.cpp]] "c.cpp"'),
                         ["[[a b.cpp]]", '"c.cpp"'])

    def test_a_quote_inside_a_bracket_argument_is_text(self):
        self.assertEqual(self.values('set(X [=[ say "hi ]=])'),
                         ["set", "(", "X", '[=[ say "hi ]=]', ")"])

    def test_a_bracket_closes_only_at_its_own_equals_run(self):
        self.assertEqual(self.values("[==[a]]b]=]c]==] d"),
                         ["[==[a]]b]=]c]==]", "d"])

    def test_a_bracket_argument_spanning_lines_reports_its_first_line(self):
        tokens = tokenize("x [[a\n#b\n]] y")
        self.assertEqual([(t.value, t.line, t.column) for t in tokens],
                         [("x", 0, 0), ("[[a\n#b\n]]", 0, 2), ("y", 2, 3)])

    def test_a_bracket_inside_an_unquoted_argument_is_text(self):
        """Only an argument's first character can open a bracket."""
        self.assertEqual(self.values("a[[b c]]"), ["a[[b", "c]]"])

    def test_a_square_bracket_opening_no_bracket_is_text(self):
        self.assertEqual(self.values("[a] [=x"), ["[a]", "[=x"])

    def test_an_unterminated_bracket_argument_raises(self):
        with self.assertRaises(CMakeParseError):
            tokenize("set(X [=[ a ]])")

    def test_a_bracket_comment_spanning_lines_is_one_comment(self):
        tokens = tokenize("#[[ a\ncpp_library(TARGET T)\n]] next")
        self.assertEqual([(t.value, t.line, t.column) for t in tokens],
                         [("#[[ a\ncpp_library(TARGET T)\n]]", 0, 0),
                          ("next", 2, 3)])

    def test_a_bracket_comment_hides_a_target(self):
        content = """
        #[==[
        cpp_library(TARGET Hidden SOURCES "gone.cpp")
        ]]
        ]==]
        cpp_library(TARGET Shown SOURCES "kept.cpp")
        """
        targets = parse_targets(content)
        self.assertEqual([t.target for t in targets], ["Shown"])
        self.assertEqual(targets[0].statement.name.line, 5)

    def test_a_bracket_comment_between_arguments_is_skipped(self):
        script = parse("f(a #[[ b ) ]] c)")
        self.assertEqual([token.value for token in script.statements[0].arguments],
                         ["a", "c"])

    def test_a_hash_then_space_then_bracket_is_a_line_comment(self):
        self.assertEqual(self.values("# [[ a\nb ]]"),
                         ["# [[ a", "b", "]]"])

    def test_an_unterminated_bracket_comment_raises(self):
        with self.assertRaises(CMakeParseError):
            tokenize("#[[ a\nb")

    def test_a_bracket_argument_in_sources_is_one_entry(self):
        content = 'cpp_library(TARGET T SOURCES PRIVATE [[a b.cpp]] "c.cpp")'
        self.assertEqual(parse_targets(content)[0].sources,
                         ["a b.cpp", "c.cpp"])

    def test_a_bracket_sentinel_opens_a_bucket(self):
        content = ("cpp_library(TARGET T SOURCES PRIVATE [[WINDOWS]] "
                   '"w.cpp" DEFAULT "d.cpp")')
        self.assertEqual(parse_targets(content)[0].sources,
                         ["w.cpp", "d.cpp"])


class TestCMakeParser(unittest.TestCase):
    """Tests for the CMakeParser class."""

    def test_empty_input(self):
        script = parse("")
        self.assertEqual(script.statements, [])

    def test_simple_statement(self):
        script = parse("foo()")
        self.assertEqual(len(script.statements), 1)
        self.assertEqual(script.statements[0].name.value, "foo")
        self.assertEqual(script.statements[0].arguments, [])

    def test_statement_with_argument(self):
        script = parse("project(MyProject)")
        self.assertEqual(len(script.statements), 1)
        stmt = script.statements[0]
        self.assertEqual(stmt.name.value, "project")
        self.assertEqual(len(stmt.arguments), 1)
        self.assertEqual(stmt.arguments[0].value, "MyProject")

    def test_statement_with_multiple_arguments(self):
        script = parse("add_library(mylib STATIC src.cpp)")
        stmt = script.statements[0]
        self.assertEqual(stmt.name.value, "add_library")
        arg_values = [a.value for a in stmt.arguments]
        self.assertEqual(arg_values, ["mylib", "STATIC", "src.cpp"])

    def test_multiple_statements(self):
        content = """
        cmake_minimum_required(VERSION 3.20)
        project(Test)
        """
        script = parse(content)
        self.assertEqual(len(script.statements), 2)
        self.assertEqual(script.statements[0].name.value, "cmake_minimum_required")
        self.assertEqual(script.statements[1].name.value, "project")

    def test_statement_with_comments(self):
        content = """
        # This is a comment
        project(Test) # inline comment
        """
        script = parse(content)
        self.assertEqual(len(script.statements), 1)
        self.assertEqual(script.statements[0].name.value, "project")

    def test_multiline_statement(self):
        content = """
        cpp_library(
            TARGET MyLib
            SOURCES
                "src/file1.cpp"
                "src/file2.cpp"
        )
        """
        script = parse(content)
        self.assertEqual(len(script.statements), 1)
        stmt = script.statements[0]
        self.assertEqual(stmt.name.value, "cpp_library")
        arg_values = [a.value for a in stmt.arguments]
        self.assertIn("TARGET", arg_values)
        self.assertIn("MyLib", arg_values)
        self.assertIn("SOURCES", arg_values)

    def test_a_nested_group_stays_inside_its_statement(self):
        script = parse("if((A) OR B)\nendif()")
        self.assertEqual([s.name.value for s in script.statements],
                         ["if", "endif"])
        self.assertEqual([token.value for token in script.statements[0].arguments],
                         ["(", "A", ")", "OR", "B"])
        self.assertEqual(script.statements[0].paren_close.column, 11)

    def test_deeply_nested_groups_close_at_the_matching_paren(self):
        script = parse("if(((A)) AND (B OR (C)))")
        self.assertEqual([token.value for token in script.statements[0].arguments],
                         ["(", "(", "A", ")", ")", "AND",
                          "(", "B", "OR", "(", "C", ")", ")"])

    def test_an_unclosed_nested_group_raises(self):
        with self.assertRaises(CMakeParseError):
            parse("if((A) OR (B)")


class TestParseArguments(unittest.TestCase):
    """Tests for the parse_arguments utility function."""

    def test_empty_arguments(self):
        result = parse_arguments([], [], [], [])
        self.assertEqual(result, {})

    def test_flag_argument(self):
        tokens = [Token("STATIC", 0, 0, 0)]
        result = parse_arguments(tokens, flags=["STATIC"], single_value=[], multi_value=[])
        self.assertEqual(result, {"STATIC": True})

    def test_single_value_argument(self):
        tokens = [Token("TARGET", 0, 0, 0), Token("mylib", 1, 0, 7)]
        result = parse_arguments(tokens, flags=[], single_value=["TARGET"], multi_value=[])
        self.assertEqual(len(result["TARGET"]), 1)
        self.assertEqual(result["TARGET"][0].value, "mylib")

    def test_multi_value_argument(self):
        tokens = [
            Token("SOURCES", 0, 0, 0),
            Token('"a.cpp"', 1, 1, 0),
            Token('"b.cpp"', 2, 2, 0),
        ]
        result = parse_arguments(tokens, flags=[], single_value=[], multi_value=["SOURCES"])
        self.assertEqual(len(result["SOURCES"]), 2)
        self.assertEqual(result["SOURCES"][0].value, '"a.cpp"')
        self.assertEqual(result["SOURCES"][1].value, '"b.cpp"')

    def test_mixed_arguments(self):
        tokens = [
            Token("STATIC", 0, 0, 0),
            Token("TARGET", 1, 0, 7),
            Token("mylib", 2, 0, 14),
            Token("SOURCES", 3, 1, 0),
            Token('"a.cpp"', 4, 2, 0),
        ]
        result = parse_arguments(
            tokens,
            flags=["STATIC"],
            single_value=["TARGET"],
            multi_value=["SOURCES"]
        )
        self.assertEqual(result["STATIC"], True)
        self.assertEqual(result["TARGET"][0].value, "mylib")
        self.assertEqual(result["SOURCES"][0].value, '"a.cpp"')

    def test_single_value_resets_after_value(self):
        tokens = [
            Token("TARGET", 0, 0, 0),
            Token("mylib", 1, 0, 7),
            Token("FOLDER", 2, 0, 13),
            Token("libs", 3, 0, 20),
        ]
        result = parse_arguments(
            tokens,
            flags=[],
            single_value=["TARGET", "FOLDER"],
            multi_value=[]
        )
        self.assertEqual(result["TARGET"][0].value, "mylib")
        self.assertEqual(result["FOLDER"][0].value, "libs")


class TestParseCppTarget(unittest.TestCase):
    """Tests for parsing cpp_binary and cpp_library targets."""

    def test_parse_simple_cpp_library(self):
        content = """
        cpp_library(
            TARGET MyLib
            SOURCES
                "src/file.cpp"
            HEADERS
                "include/file.h"
        )
        """
        targets = parse_targets(content, "path/to/lib")
        self.assertEqual(len(targets), 1)
        target = targets[0]
        self.assertIsInstance(target, CppLibrary)
        self.assertEqual(target.target, "MyLib")
        self.assertEqual(target.sources, ["src/file.cpp"])
        self.assertEqual(target.headers, ["include/file.h"])
        self.assertEqual(target.cmake_lists_path, "path/to/lib")

    def test_parse_simple_cpp_binary(self):
        content = """
        cpp_binary(
            TARGET MyApp
            SOURCES
                "main.cpp"
        )
        """
        targets = parse_targets(content)
        self.assertEqual(len(targets), 1)
        target = targets[0]
        self.assertIsInstance(target, CppBinary)
        self.assertEqual(target.target, "MyApp")
        self.assertEqual(target.sources, ["main.cpp"])

    def test_parse_with_dependencies(self):
        content = """
        cpp_library(
            TARGET MyLib
            SOURCES
                "src/file.cpp"
            DEPENDENCIES
                PUBLIC
                    OtherLib
                    ThirdLib
                PRIVATE
                    PrivateLib
        )
        """
        targets = parse_targets(content)
        target = targets[0]
        self.assertEqual(target.public_dependencies, ["OtherLib", "ThirdLib"])
        self.assertEqual(target.private_dependencies, ["PrivateLib"])

    def test_parse_with_working_directory(self):
        content = """
        cpp_binary(
            TARGET MyApp
            SOURCES "main.cpp"
            WORKING_DIRECTORY ${CMAKE_CURRENT_SOURCE_DIR}
        )
        """
        targets = parse_targets(content)
        target = targets[0]
        self.assertIsNotNone(target.working_directory)

    def test_parse_with_static_flag(self):
        content = """
        cpp_library(
            STATIC
            TARGET MyLib
            SOURCES "lib.cpp"
        )
        """
        targets = parse_targets(content)
        self.assertEqual(len(targets), 1)
        self.assertEqual(targets[0].target, "MyLib")

    def test_get_all_dependencies(self):
        content = """
        cpp_library(
            TARGET MyLib
            SOURCES "lib.cpp"
            DEPENDENCIES
                PUBLIC LibA
                PRIVATE LibB LibC
        )
        """
        targets = parse_targets(content)
        target = targets[0]
        all_deps = target.get_all_dependencies()
        self.assertIn("LibA", all_deps)
        self.assertIn("LibB", all_deps)
        self.assertIn("LibC", all_deps)


class TestParseFlatbufferCppLibrary(unittest.TestCase):
    """Tests for parsing flatbuffer_cpp_library targets."""

    def test_parse_flatbuffer_library(self):
        content = """
        flatbuffer_cpp_library(
            TARGET MySchemas
            SCHEMAS
                "schema1.fbs"
                "schema2.fbs"
            DEPENDENCIES
                OtherSchema
        )
        """
        targets = parse_targets(content, "path/to/schemas")
        self.assertEqual(len(targets), 1)
        target = targets[0]
        self.assertIsInstance(target, FlatbuffersCppTarget)
        self.assertEqual(target.target, "MySchemas")
        self.assertEqual(target.schemas, ["schema1.fbs", "schema2.fbs"])
        self.assertEqual(target.dependencies, ["OtherSchema"])
        self.assertEqual(target.cmake_lists_path, "path/to/schemas")

    def test_flatbuffer_third_party_is_false(self):
        content = """
        flatbuffer_cpp_library(
            TARGET MySchemas
            SCHEMAS "schema.fbs"
        )
        """
        targets = parse_targets(content)
        target = targets[0]
        self.assertFalse(target.third_party)


class TestMixedTargets(unittest.TestCase):
    """Tests for parsing files with multiple target types."""

    def test_parse_multiple_targets(self):
        content = """
        cpp_library(
            TARGET LibA
            SOURCES "a.cpp"
        )

        cpp_library(
            TARGET LibB
            SOURCES "b.cpp"
        )

        cpp_binary(
            TARGET App
            SOURCES "main.cpp"
        )

        flatbuffer_cpp_library(
            TARGET Schemas
            SCHEMAS "types.fbs"
        )
        """
        targets = parse_targets(content)
        self.assertEqual(len(targets), 4)

        lib_a = targets[0]
        self.assertIsInstance(lib_a, CppLibrary)
        self.assertEqual(lib_a.target, "LibA")

        lib_b = targets[1]
        self.assertIsInstance(lib_b, CppLibrary)
        self.assertEqual(lib_b.target, "LibB")

        app = targets[2]
        self.assertIsInstance(app, CppBinary)
        self.assertEqual(app.target, "App")

        schemas = targets[3]
        self.assertIsInstance(schemas, FlatbuffersCppTarget)
        self.assertEqual(schemas.target, "Schemas")

    def test_ignores_other_statements(self):
        content = """
        cmake_minimum_required(VERSION 3.20)
        project(MyProject)

        cpp_library(
            TARGET MyLib
            SOURCES "lib.cpp"
        )

        install(TARGETS MyLib)
        """
        targets = parse_targets(content)
        self.assertEqual(len(targets), 1)
        self.assertEqual(targets[0].target, "MyLib")


class TestEdgeCases(unittest.TestCase):
    """Tests for edge cases and error handling."""

    def test_empty_sources_and_headers(self):
        content = """
        cpp_library(
            TARGET EmptyLib
        )
        """
        # This should raise an error since SOURCES is expected
        # But for flexibility, our parser allows empty sources
        targets = parse_targets(content)
        self.assertEqual(len(targets), 1)
        self.assertEqual(targets[0].sources, [])
        self.assertEqual(targets[0].headers, [])

    def test_quoted_and_unquoted_values(self):
        content = """
        cpp_library(
            TARGET MyLib
            SOURCES
                "quoted.cpp"
            HEADERS
                unquoted.h
        )
        """
        targets = parse_targets(content)
        target = targets[0]
        self.assertEqual(target.sources, ["quoted.cpp"])
        # Unquoted values should pass through (strip_quotes handles both)
        self.assertEqual(target.headers, ["unquoted.h"])

    def test_token_index_assignment(self):
        tokens = tokenize("a b c")
        self.assertEqual(tokens[0].index, 0)
        self.assertEqual(tokens[1].index, 1)
        self.assertEqual(tokens[2].index, 2)

    def test_script_preserves_tokens(self):
        content = "foo(bar)"
        script = parse(content)
        self.assertEqual(len(script.tokens), 4)  # foo, (, bar, )
        self.assertEqual(len(script.statements), 1)


class TestCMakeScriptDataclass(unittest.TestCase):
    """Tests for the CMakeScript dataclass."""

    def test_cmake_script_creation(self):
        tokens = [Token("test", 0, 0, 0)]
        statements = []
        script = CMakeScript(tokens=tokens, statements=statements)
        self.assertEqual(script.tokens, tokens)
        self.assertEqual(script.statements, statements)


class TestCppTargetDataclass(unittest.TestCase):
    """Tests for CppTarget and its subclasses."""

    def test_cpp_library_defaults(self):
        lib = CppLibrary(
            cmake_lists_path="path",
            target="test",
            sources=[],
            headers=[],
            public_dependencies=[],
            private_dependencies=[]
        )
        self.assertIsNone(lib.working_directory)
        self.assertFalse(lib.third_party)
        self.assertIsNone(lib.statement)

    def test_cpp_binary_defaults(self):
        binary = CppBinary(
            cmake_lists_path="path",
            target="test",
            sources=["main.cpp"],
            headers=[],
            public_dependencies=[],
            private_dependencies=[]
        )
        self.assertIsNone(binary.working_directory)
        self.assertFalse(binary.third_party)

    def test_third_party_flag(self):
        lib = CppLibrary(
            cmake_lists_path=None,
            target="external",
            sources=[],
            headers=["external.h"],
            public_dependencies=[],
            private_dependencies=[],
            third_party=True
        )
        self.assertTrue(lib.third_party)


class TestTargetDirectories(unittest.TestCase):
    """header_directory and source_directory resolve as cpp_target does."""

    ROOT = PurePosixPath("/src")

    def library(self, header_dir=None, source_dir=None, cmake_lists_path="Lib"):
        return CppLibrary(
            cmake_lists_path=cmake_lists_path,
            target="Lib",
            sources=[],
            headers=[],
            public_dependencies=[],
            private_dependencies=[],
            header_dir=header_dir,
            source_dir=source_dir,
        )

    def test_unset_directories_take_the_rule_s_defaults(self):
        lib = self.library()
        self.assertEqual(lib.header_directory(self.ROOT),
                         PurePosixPath("/src/Lib/Include"))
        self.assertEqual(lib.source_directory(self.ROOT),
                         PurePosixPath("/src/Lib"))

    def test_an_empty_directory_takes_the_rule_s_default(self):
        lib = self.library(header_dir="", source_dir="")
        self.assertEqual(lib.header_directory(self.ROOT),
                         PurePosixPath("/src/Lib/Include"))
        self.assertEqual(lib.source_directory(self.ROOT),
                         PurePosixPath("/src/Lib"))

    def test_a_target_at_the_root_resolves_from_the_root(self):
        lib = self.library(cmake_lists_path=None)
        self.assertEqual(lib.header_directory(self.ROOT),
                         PurePosixPath("/src/Include"))
        self.assertEqual(lib.source_directory(self.ROOT), PurePosixPath("/src"))

    def test_a_relative_directory_is_taken_from_the_cmake_lists(self):
        lib = self.library(header_dir="Testing/Include", source_dir="Impl")
        self.assertEqual(lib.header_directory(self.ROOT),
                         PurePosixPath("/src/Lib/Testing/Include"))
        self.assertEqual(lib.source_directory(self.ROOT),
                         PurePosixPath("/src/Lib/Impl"))

    def test_each_list_directory_variable_names_the_cmake_lists_directory(self):
        for variable in ("${CMAKE_CURRENT_LIST_DIR}",
                         "${CMAKE_CURRENT_SOURCE_DIR}"):
            with self.subTest(variable=variable):
                lib = self.library(header_dir=variable, source_dir=variable)
                self.assertEqual(lib.header_directory(self.ROOT),
                                 PurePosixPath("/src/Lib"))
                self.assertEqual(lib.source_directory(self.ROOT),
                                 PurePosixPath("/src/Lib"))

    def test_a_path_below_a_list_directory_variable_is_kept(self):
        lib = self.library(header_dir="${CMAKE_CURRENT_LIST_DIR}/Public")
        self.assertEqual(lib.header_directory(self.ROOT),
                         PurePosixPath("/src/Lib/Public"))

    def test_any_other_variable_is_unresolvable(self):
        for written in ("${GENERATED_DIR}",
                        "${GENERATED_DIR}/Include",
                        "${CMAKE_CURRENT_LIST_DIR}/${SUBDIR}",
                        "${CMAKE_CURRENT_LIST_DIRECTORY}",
                        "$ENV{HOME}/Include",
                        "$CACHE{HEADERS}",
                        "$<TARGET_PROPERTY:Lib,DIR>"):
            with self.subTest(written=written):
                self.assertIsNone(
                    self.library(header_dir=written).header_directory(self.ROOT))

    def test_an_escape_or_a_list_is_unresolvable(self):
        """CMake reads `Gen\\ Src` as `Gen Src` and `A;B` as a list."""
        for written in (r"Gen\ Src",
                        r"Gen\;Src",
                        r"Gen\tSrc",
                        r"${CMAKE_CURRENT_LIST_DIR}/Gen\ Src",
                        "A;B",
                        "${CMAKE_CURRENT_LIST_DIR}/A;B"):
            with self.subTest(written=written):
                self.assertIsNone(resolve_list_directory(
                    PurePosixPath("/src/Lib"), written))

    def test_a_parsed_directory_holding_an_escape_is_unresolvable(self):
        for written in (r"Gen\ Src", r'"Gen\ Src"', r"[[Gen\ Src]]"):
            with self.subTest(written=written):
                target = parse_targets(
                    f"cpp_library(TARGET Lib SOURCE_DIR {written})",
                    "Runtime")[0]
                self.assertIsNone(target.source_directory(self.ROOT))

    def test_a_value_is_not_unquoted_again(self):
        """The parse already removed the quoting; `[[Src]]` is a name."""
        self.assertEqual(
            resolve_list_directory(PurePosixPath("/src/Lib"), '[[Src]]'),
            PurePosixPath("/src/Lib/[[Src]]"))

    def test_a_quoted_directory_resolves_once_unquoted(self):
        target = parse_targets(
            'cpp_library(TARGET Lib SOURCE_DIR "[[Src]]")', "Runtime")[0]
        self.assertEqual(target.source_directory(self.ROOT),
                         PurePosixPath("/src/Runtime/[[Src]]"))

    def test_a_parsed_header_dir_resolves(self):
        targets = parse_targets("""
cpp_library(
    TARGET Lib
    HEADER_DIR "${CMAKE_CURRENT_LIST_DIR}"
    SOURCES
        PUBLIC
            "Lib.hpp"
)
""", "Runtime")
        self.assertEqual(targets[0].header_directory(self.ROOT),
                         PurePosixPath("/src/Runtime"))

    def test_an_unquoted_directory_is_read_whole(self):
        """An unquoted argument abutting a variable is one argument to CMake."""
        target = parse_targets("""
cpp_library(
    TARGET Lib
    HEADER_DIR ${CMAKE_CURRENT_LIST_DIR}/Include
    SOURCE_DIR Src/${GENERATED}
)
""", "Runtime")[0]
        self.assertEqual(target.header_dir, "${CMAKE_CURRENT_LIST_DIR}/Include")
        self.assertEqual(target.source_dir, "Src/${GENERATED}")
        self.assertEqual(target.unknown_keywords, [])
        self.assertEqual(target.header_directory(self.ROOT),
                         PurePosixPath("/src/Runtime/Include"))
        self.assertIsNone(target.source_directory(self.ROOT))


class TestProject(unittest.TestCase):
    """What the CMakeLists.txt files around a target say about its project."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def write(self, name, text=''):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')

    def project(self, folder='.'):
        _project_in.cache_clear()
        return project_of(self.root / folder)

    def test_the_closest_project_counts(self):
        self.write('CMakeLists.txt', 'project(App CXX)\n')
        self.write('Source/Core/CMakeLists.txt', 'cpp_library(TARGET Core)\n')
        self.write('Source/Sound/CMakeLists.txt', 'project("Sound")\ntargets_configure(SOURCE_ROOT src)\n')
        app = self.project('Source/Core')
        self.assertEqual((app.name, app.source_root, app.header_dir), ('App', self.root / 'Source', None))
        self.assertEqual(self.project('Source/Core/Include/core'), app)
        sound = self.project('Source/Sound/src/Mix')
        self.assertEqual((sound.name, sound.source_root), ('Sound', self.root / 'Source/Sound/src'))

    def test_settings(self):
        for text, source_root, header_dir in (
                ('targets_configure(TESTING HEADER_DIR include SOURCE_ROOT .)', '.', 'include'),
                ('targets_configure(SOURCE_ROOT ${CMAKE_CURRENT_SOURCE_DIR}/src)', 'src', None),
                ('targets_configure(SOURCE_ROOT ${SOMEWHERE} HEADER_DIR ${SOMEWHERE})', None, '$'),
                ('include(settings.cmake)', 'code', 'api')):
            with self.subTest(text=text):
                self.write('settings.cmake', 'targets_configure(HEADER_DIR api SOURCE_ROOT code)\n')
                self.write('CMakeLists.txt', f'project(App)\n{text}\n')
                found = self.project()
                self.assertEqual(found.source_root and found.source_root.resolve(),
                                 source_root and (self.root / source_root).resolve())
                self.assertEqual(found.header_dir, header_dir)

    def test_what_only_cmake_can_tell(self):
        self.write('CMakeLists.txt', 'project(${NAME})\n')
        self.assertIsNone(self.project().name)
        self.write('CMakeLists.txt', 'project(App\n')
        found = self.project()
        self.assertEqual((found.name, found.source_root, found.header_dir), (None, None, '$'))

    def test_a_library_gets_its_header_dir(self):
        self.write('CMakeLists.txt', 'project(App)\n')
        for call, header_dir, unknown in (
                ('SOURCES PUBLIC a.h', '$Include', {
                    'HEADER_DIR': f'there is no folder {self.root.as_posix()}/Lib/Include'}),
                # Rules make these headers, and an expression says nothing about a folder.
                ('SOURCES PUBLIC MadeHeaders', None, {}), ('SOURCES PUBLIC ${headers}', None, {}),
                ('HEADER_DIR api SOURCES PUBLIC a.h', 'api', {}),
                ('SOURCES PRIVATE a.cpp', None, {}),
                ('SOURCE_DIR ${somewhere} SOURCES PRIVATE a.cpp', None, {
                    'SOURCE_DIR': 'SOURCE_DIR cannot be resolved without CMake'})):
            with self.subTest(call=call):
                _project_in.cache_clear()
                target = parse_targets(f'cpp_library(TARGET Lib {call})')[0]
                add_project_settings([target], self.root / 'Lib')
                self.assertEqual(target.project.name, 'App')
                self.assertEqual(target.header_dir, header_dir)
                self.assertEqual(target.unknown_directories(self.root / 'Lib'), unknown)


class TestConditions(unittest.TestCase):
    """Tests for when the calls of a file run."""

    def test_a_condition_means_what_cmake_makes_of_it(self):
        for text, meaning in (
                ('A', lambda a, b, c: a),
                ('NOT A AND B', lambda a, b, c: not a and b),
                ('NOT (A OR B) AND C', lambda a, b, c: not (a or b) and c),
                ('NOT(A AND NOT B)', lambda a, b, c: not a or b),
                ('A OR (B AND C)', lambda a, b, c: a or (b and c)),
                # AND does not come first. Terms and results are joined in pairs.
                ('A OR B AND C', lambda a, b, c: (a or b) and c),
                ('A AND B OR C', lambda a, b, c: (a and b) or c),
                ('A OR B OR C AND A', lambda a, b, c: (a or b) or (c and a)),
                ('A OR B AND C OR A AND B', lambda a, b, c: ((a or b) and (c or a)) and b),
                ('A # (why\n    OR B', lambda a, b, c: a or b)):
            words = [token.value for token in parse(f'if({text})\nendif()\n').statements[0].arguments]
            for values in itertools.product((True, False), repeat=3):
                with self.subTest(text=text, values=values):
                    self.assertIs(evaluate(parse_condition(words), dict(zip('ABC', values))), meaning(*values))

    def test_a_term_can_have_several_words(self):
        for words, term in ((['CMAKE_SYSTEM_NAME', 'STREQUAL', '"Linux"'], 'CMAKE_SYSTEM_NAME STREQUAL "Linux"'),
                            (['TARGET', '"Core"'], 'TARGET Core'), ([], ''), (['A', '(', 'B'], 'A ( B')):
            with self.subTest(words=words):
                self.assertEqual(parse_condition(words), ('is', term))
                self.assertEqual(parse_condition(['NOT', *words]), ('not', term))
        # A text that is no condition is a term as well.
        self.assertEqual(parse_condition(['A', ')', 'B']), ('is', 'A ) B'))

    def test_what_a_condition_still_depends_on(self):
        condition = parse_condition('A AND ( NOT B OR C )'.split())
        for known, result in (({}, 'A'), ({'A': False}, False), ({'A': True}, 'B'), ({'A': True, 'B': False}, True),
                              ({'B': True}, 'A'), ({'A': True, 'B': True}, 'C'), ({'B': True, 'C': False}, False)):
            with self.subTest(known=known):
                self.assertEqual(evaluate(condition, known), result)

    def test_when_a_call_runs(self):
        script = parse('''
if(A)
  one()
elseif(B)
  two()
else()
  three()
  if(C)
    return()
  endif()
  four()
endif()
five()
function(helper)
  if(D)
    return()
  endif()
endfunction()
six()
''')
        conditions = script.conditions()
        calls = {statement.command: conditions[id(statement)] for statement in script.calls()}
        for name, meaning in (('one', lambda a, b, c: a), ('two', lambda a, b, c: not a and b),
                              ('three', lambda a, b, c: not a and not b),
                              ('four', lambda a, b, c: not a and not b and not c),
                              ('five', lambda a, b, c: a or b or not c), ('six', lambda a, b, c: a or b or not c)):
            for values in itertools.product((True, False), repeat=3):
                with self.subTest(name=name, values=values):
                    self.assertIs(evaluate(calls[name], dict(zip('ABC', values))), meaning(*values))

    def test_a_guard_against_a_second_run_is_no_condition(self):
        core, unless = 'cpp_library(TARGET Core)\n', 'if(NOT TARGET {})\n{}endif()\n'
        for content, command, always in (
                (unless.format('Core', core), 'cpp_library', True),
                (unless.format('"App::Core"', core), 'cpp_library', True),
                (unless.format('Core AND A', core), 'cpp_library', False),
                (unless.format('Other', core), 'cpp_library', False),
                (unless.format('Core', 'cpp_test(TARGET CoreTest)\nadd_library(Core)\n'), 'cpp_test', True),
                (core + unless.format('Core', 'cpp_test(TARGET CoreTest)\n'), 'cpp_test', False),
                ('if(TARGET Core)\n  return()\nendif()\n' + core, 'cpp_library', True),
                ('if(TARGET Other)\n  return()\nendif()\n' + core, 'cpp_library', False),
                # The directory can declare the target.
                (unless.format('Other', 'add_subdirectory(Other)\n'), 'add_subdirectory', True),
                (unless.format('Other', 'targets_import_all()\n'), 'targets_import_all', True)):
            with self.subTest(content=content):
                script = parse(content)
                conditions = script.conditions()
                call = next(statement for statement in script.calls() if statement.command == command)
                self.assertIs(evaluate(conditions[id(call)], {}) is True, always)
        self.assertEqual([*parse(core).conditions().values()], [ALWAYS])


class TestReadAsSpelled(unittest.TestCase):
    """A value is read by its spelling only when CMake reads it so too."""

    def test_a_plain_value_is_read_as_spelled(self):
        for value in ("", "Src", "Gen Src/A.cpp", "../Include", "[[Src]]",
                      "C:/Program Files"):
            with self.subTest(value=value):
                self.assertTrue(read_as_spelled(value))

    def test_a_reference_an_escape_a_list_or_a_piece_is_not(self):
        for value in ("${X}", "$ENV{HOME}", "$<CONFIG>", "a$b",
                      r"Gen\ Src", r"a\;b", r"a\tb", "\\",
                      "A.cpp;B.cpp", ";", "last.cpp>"):
            with self.subTest(value=value):
                self.assertFalse(read_as_spelled(value))


class TestMoreOfTheRules(unittest.TestCase):
    """Fields that the maintenance scripts need, and calls that need some care."""

    def test_a_byte_order_mark_is_skipped(self):
        for text in ('\ufeffcpp_binary(TARGET A)', '\ufeff# comment\ncpp_binary(TARGET A)',
                     '\ufeff\r\ncpp_binary(TARGET A)'):
            with self.subTest(text=text):
                target = parse_targets(text)[0]
                self.assertEqual(target.target, 'A')
                name = target.statement.name
                self.assertTrue(text.split('\n')[name.line][name.column:].startswith('cpp_binary('))

    def test_calls_that_say_too_little(self):
        text = 'cpp_binary(${arguments})\ncpp_library(TARGET Lib)\n'
        with self.assertRaises(CMakeParseError):
            parse_targets(text)
        errors = []
        self.assertEqual([target.target for target in parse_targets(text, unreadable=errors)], ['Lib'])
        self.assertEqual(len(errors), 1)
        self.assertIn('Missing TARGET', str(errors[0]))

    def test_cpp_target(self):
        program, library = parse_targets('cpp_target(TARGET A TYPE EXECUTABLE SOURCES a.cpp)\n'
                                         'cpp_target(TYPE LIBRARY TARGET B SOURCES PUBLIC b.h)\n')
        self.assertIsInstance(program, CppBinary)
        self.assertEqual(program.sources, ['a.cpp'])
        self.assertIsInstance(library, CppLibrary)
        self.assertEqual(library.headers, ['b.h'])

    def test_more_fields(self):
        target = parse_targets('cpp_library(TARGET A EXPORT_HEADER NAMESPACE_ROOT .. INCLUDES PUBLIC x '
                               'DATA pages WINDOWS "a b.txt")')[0]
        self.assertTrue(target.export_header)
        self.assertEqual(target.includes, ['x'])
        self.assertEqual(target.namespace_root, '..')
        self.assertEqual(target.data, ['pages', 'a b.txt'])
        target = parse_targets('cpp_library(TARGET A SOURCES PUBLIC a.h WINDOWS b.h PRIVATE c.cpp LINUX d.cpp '
                               'MACOS c.cpp d.cpp HEADERS WINDOWS e.h)')[0]
        self.assertEqual(target.platforms, {'a.h': {''}, 'b.h': {'WINDOWS'}, 'c.cpp': {'', 'MACOS'},
                                            'd.cpp': {'LINUX', 'MACOS'}, 'e.h': {'WINDOWS'}})
        target = parse_targets('cpp_library(TARGET A)')[0]
        self.assertEqual((target.export_header, target.includes, target.namespace_root, target.data),
                         (False, [], None, []))
        schemas = parse_targets('flatbuffer_cpp_library(TARGET S SCHEMAS a.fbs SCHEMA_ROOT_DIR .. '
                                'INCLUDE_PREFIX "game" DEPENDENCIES "${LIBS}")')[0]
        self.assertEqual((schemas.schema_root, schemas.include_prefix, schemas.dependencies),
                         ('..', 'game', ['${LIBS}']))

    def test_what_a_rule_makes(self):
        for arguments, outputs, complete in (
                ('OUTPUTS a.h b/c.h', ['a.h', 'b/c.h'], True),
                ('OUTPUTS LINUX a.h WINDOWS b.h', ['a.h', 'b.h'], True),
                ('FOR_EACH x.txt y.txt OUTPUTS <STEM>.h', ['x.h', 'y.h'], True),
                ('OUTPUTS ${name}.h b.h', ['b.h'], False),
                ('FOR_EACH ${files} OUTPUTS <STEM>.h', [], False),
                ('FOR_EACH OtherRule OUTPUTS <STEM>.h', ['OtherRule.h'], False),
                ('OUTPUTS a.h OUTPUT_DIRECTORIES more', ['a.h'], False)):
            with self.subTest(arguments=arguments):
                rule = parse_genrule(parse(f'genrule(TARGET G TOOL t.py {arguments})').statements[0])
                self.assertEqual((rule.outputs, rule.complete), (outputs, complete))


class TestRealWorldCMakeLists(unittest.TestCase):
    """Integration tests with realistic CMakeLists content."""

    def test_complex_cmake_file(self):
        content = """
# My Project CMakeLists.txt
cmake_minimum_required(VERSION 3.20)
project(MyProject CXX)

# Main library
cpp_library(
    TARGET Core
    SOURCES
        "src/Core.cpp"
        "src/Utils.cpp"
    HEADERS
        "include/Core.h"
        "include/Utils.h"
    DEPENDENCIES
        PUBLIC
            fmt::fmt
            spdlog::spdlog
        PRIVATE
            internal_helper
)

# Main application
cpp_binary(
    TARGET MyApp
    SOURCES
        "src/main.cpp"
    DEPENDENCIES
        Core
)

# Schema definitions
flatbuffer_cpp_library(
    TARGET Schemas
    SCHEMAS
        "schemas/messages.fbs"
        "schemas/config.fbs"
    DEPENDENCIES
        BaseSchemas
)
"""
        targets = parse_targets(content, "MyProject")

        # Verify we got all three targets
        self.assertEqual(len(targets), 3)

        # Check Core library
        core = targets[0]
        self.assertIsInstance(core, CppLibrary)
        self.assertEqual(core.target, "Core")
        self.assertEqual(len(core.sources), 2)
        self.assertEqual(len(core.headers), 2)
        self.assertIn("fmt::fmt", core.public_dependencies)
        self.assertIn("spdlog::spdlog", core.public_dependencies)
        self.assertIn("internal_helper", core.private_dependencies)

        # Check MyApp binary
        app = targets[1]
        self.assertIsInstance(app, CppBinary)
        self.assertEqual(app.target, "MyApp")
        self.assertEqual(app.sources, ["src/main.cpp"])
        self.assertIn("Core", app.private_dependencies)

        # Check Schemas
        schemas = targets[2]
        self.assertIsInstance(schemas, FlatbuffersCppTarget)
        self.assertEqual(schemas.target, "Schemas")
        self.assertEqual(len(schemas.schemas), 2)
        self.assertIn("BaseSchemas", schemas.dependencies)


if __name__ == "__main__":
    unittest.main()
