"""
CMake Parser - Tokenizes and parses CMakeLists.txt files.

This module provides functionality to:
- Tokenize CMake scripts into tokens
- Parse tokens into statement structures
- Parse specific CMake macros (cpp_binary, cpp_library, flatbuffer_cpp_library)
"""

import dataclasses
import functools
import os
import re
import sys
from pathlib import Path
from typing import Dict, FrozenSet, Iterable, List, Optional, Set, Tuple, Union


# When a call runs, as a tree. ("and", ...) and ("or", ...) hold others, and ("is", term) and
# ("not", term) are what if() asks for, such as "WIN32" or "TARGET Core".
Condition = Tuple
ALWAYS: Condition = ("and",)


# =============================================================================
# Data Classes
# =============================================================================

@dataclasses.dataclass
class Token:
    """Represents a single token in a CMake script."""
    value: str
    index: int
    line: int
    column: int

    def __repr__(self) -> str:
        return f"Token({self.value!r}, line={self.line}, col={self.column})"


@dataclasses.dataclass
class Statement:
    """Represents a CMake function/macro call statement."""
    name: Token
    paren_open: Token
    arguments: List[Token]
    paren_close: Token

    @property
    def command(self) -> str:
        """The name of the command in lower case, because CMake ignores the case."""
        return self.name.value.lower()


@dataclasses.dataclass(frozen=True)
class Project:
    """What the CMakeLists.txt that calls project() says about the targets of the project."""
    directory: Path
    # Its name, or None when only CMake can tell it.
    name: Optional[str]
    # The folder that labels start from, or None when only CMake can tell it.
    source_root: Optional[Path]
    # HEADER_DIR of targets_configure(): a directory that is relative to that of each library, or a
    # full path, which the call gives with a variable. UNKNOWN_DIRECTORY when only CMake can tell
    # it. None without that setting.
    header_dir: Optional[str]


@dataclasses.dataclass
class CppTarget:
    """Base class for C++ build targets.

    `headers` is the target's public interface -- what `SOURCES PUBLIC` lists,
    plus the deprecated `HEADERS` spelling -- and resolves against
    `header_dir`. `sources` is the implementation, from `SOURCES PRIVATE` and
    from the deprecated bare list, and resolves against `source_dir`. The two
    are separate because visibility is what decides whether an include makes a
    dependency PUBLIC or PRIVATE; a parse that merged them could not tell.
    """
    cmake_lists_path: Optional[str]
    target: str
    sources: List[str]
    headers: List[str]
    public_dependencies: List[str]
    private_dependencies: List[str]
    working_directory: Optional[str] = None
    third_party: bool = False
    statement: Optional[Statement] = None
    # Overrides of the directories the two file lists resolve against. None
    # means the rule's default: `<cmake_lists_path>/Include` for headers and
    # `<cmake_lists_path>` for sources.
    header_dir: Optional[str] = None
    source_dir: Optional[str] = None
    # Keywords this parser does not know, in call order. Preserved rather than
    # raised on, so a Targets release that adds a keyword degrades to a warning
    # instead of taking every consumer down.
    unknown_keywords: List[str] = dataclasses.field(default_factory=list)
    # Headers to precompile, as (group, entry) with the group 'public' or
    # 'private'. An entry keeps its angle brackets or quotes.
    precompiled: "List[tuple[str, str]]" = dataclasses.field(default_factory=list)
    # The files and folders under DATA, which resolve like `sources`.
    data: List[str] = dataclasses.field(default_factory=list)
    # NAMESPACE_ROOT as the call gives it.
    namespace_root: Optional[str] = None
    # Whether the call has EXPORT_HEADER, and the folders under INCLUDES, which
    # can offer headers that no list names.
    export_header: bool = False
    includes: List[str] = dataclasses.field(default_factory=list)
    # The platforms that a file under SOURCES or HEADERS is for, with '' for
    # one that is listed for all.
    platforms: "Dict[str, Set[str]]" = dataclasses.field(default_factory=dict)
    # The project that the call belongs to, once add_project_settings has run.
    project: Optional[Project] = None
    # For a target of a package: the package, and the names of all its targets
    # that its files tell. `target` is the most likely one of them.
    package: str = ""
    package_targets: List[str] = dataclasses.field(default_factory=list)
    # What CMakeScript.conditions tells about the call.
    condition: Condition = ALWAYS

    def get_all_dependencies(self) -> List[str]:
        """Return all dependencies (public and private)."""
        return self.public_dependencies + self.private_dependencies

    def header_directory(self, source_root: Path) -> Optional[Path]:
        """The directory `headers` resolve against, as the rule resolves it.

        Args:
            source_root: Directory `cmake_lists_path` is relative to.

        Returns:
            What header_directory_in returns for
            `<source_root>/<cmake_lists_path>`.
        """
        return self.header_directory_in(self._list_directory(source_root))

    def source_directory(self, source_root: Path) -> Optional[Path]:
        """The directory `sources` resolve against, as the rule resolves it.

        Args:
            source_root: Directory `cmake_lists_path` is relative to.

        Returns:
            What source_directory_in returns for
            `<source_root>/<cmake_lists_path>`.
        """
        return self.source_directory_in(self._list_directory(source_root))

    def header_directory_in(self, cmake_lists_dir: Path) -> Optional[Path]:
        """The directory `headers` resolve against, from the declaring file.

        For a caller that holds the directory of the CMakeLists.txt declaring
        this target rather than the root `cmake_lists_path` is relative to.

        Args:
            cmake_lists_dir: Directory of the CMakeLists.txt that declares
                this target.

        Returns:
            `<cmake_lists_dir>/Include` when HEADER_DIR is unset or empty,
            and otherwise HEADER_DIR as resolve_list_directory reads it. None
            when HEADER_DIR is not one resolve_list_directory can read as
            CMake does: it holds a variable only a configure could expand, an
            escape or a `;`.
        """
        return resolve_list_directory(cmake_lists_dir,
                                      self.header_dir or "Include")

    def source_directory_in(self, cmake_lists_dir: Path) -> Optional[Path]:
        """The directory `sources` resolve against, from the declaring file.

        For a caller that holds the directory of the CMakeLists.txt declaring
        this target rather than the root `cmake_lists_path` is relative to.

        Args:
            cmake_lists_dir: Directory of the CMakeLists.txt that declares
                this target.

        Returns:
            `cmake_lists_dir` itself when SOURCE_DIR is unset or empty, and
            otherwise SOURCE_DIR as resolve_list_directory reads it. None
            when SOURCE_DIR is not one resolve_list_directory can read as
            CMake does: it holds a variable only a configure could expand, an
            escape or a `;`.
        """
        return resolve_list_directory(cmake_lists_dir, self.source_dir or ".")

    def unknown_directories(self, cmake_lists_dir: Path) -> "Dict[str, str]":
        """Why files of this target cannot be looked up.

        Args:
            cmake_lists_dir: Directory of the CMakeLists.txt that declares
                this target.

        Returns:
            A clause for a message under HEADER_DIR, SOURCE_DIR, both or
            neither: for each directory that is not known and has files.
        """
        found = {}
        if self.headers and self.header_directory_in(cmake_lists_dir) is None:
            found["HEADER_DIR"] = "HEADER_DIR cannot be resolved without CMake"
            if self.header_dir == NO_HEADER_FOLDER:
                found["HEADER_DIR"] = f"there is no folder {(cmake_lists_dir / 'Include').as_posix()}"
        if self.sources and self.source_directory_in(cmake_lists_dir) is None:
            found["SOURCE_DIR"] = "SOURCE_DIR cannot be resolved without CMake"
        return found

    def _list_directory(self, source_root: Path) -> Path:
        """The directory of the CMakeLists.txt declaring this target.

        Args:
            source_root: Directory `cmake_lists_path` is relative to.

        Returns:
            `<source_root>/<cmake_lists_path>`, or `source_root` when the
            target has no `cmake_lists_path`.
        """
        return source_root / (self.cmake_lists_path or "")


@dataclasses.dataclass
class CppBinary(CppTarget):
    """Represents a cpp_binary() target."""
    pass


@dataclasses.dataclass
class CppLibrary(CppTarget):
    """Represents a cpp_library() target."""
    pass


@dataclasses.dataclass
class CppTest(CppTarget):
    """Represents a cpp_test() target.

    Nothing links a test, so its lists are plain and every entry is private:
    `headers` holds only what the deprecated HEADERS keyword lists.
    """
    pass


@dataclasses.dataclass
class FlatbuffersCppTarget:
    """Represents a flatbuffer_cpp_library() target."""
    cmake_lists_path: Optional[str]
    target: str
    schemas: List[str]
    dependencies: List[str]
    statement: Optional[Statement] = None
    # Keywords this parser does not know, in call order. See CppTarget.
    unknown_keywords: List[str] = dataclasses.field(default_factory=list)
    # SCHEMA_ROOT_DIR and INCLUDE_PREFIX as the call gives them.
    schema_root: Optional[str] = None
    include_prefix: str = ""
    # The project that the call belongs to, and its condition. See CppTarget.
    project: Optional[Project] = None
    condition: Condition = ALWAYS

    @property
    def third_party(self) -> bool:
        return False

    def get_all_dependencies(self) -> List[str]:
        """Return all dependencies."""
        return self.dependencies


@dataclasses.dataclass
class GeneratedFiles:
    """What a genrule() or targets_codegen() makes, under the names that other files include."""
    target: str
    outputs: List[str]
    complete: bool = True  # Whether it makes nothing else


@dataclasses.dataclass
class CMakeScript:
    """Represents a parsed CMake script."""
    tokens: List[Token]
    statements: List[Statement]

    def calls(self) -> List[Statement]:
        """The statements outside of function() and macro().

        One inside of them runs wherever the function is called, so neither its relative paths
        nor its names mean anything in this file.
        """
        result = []
        depth = 0
        for statement in self.statements:
            if statement.command in ("function", "macro"):
                depth += 1
            elif statement.command in ("endfunction", "endmacro"):
                depth = max(depth - 1, 0)
            elif not depth:
                result.append(statement)
        return result

    def conditions(self) -> "Dict[int, Condition]":
        """When each of the calls() runs, by the id() of the statement.

        That is what the if() blocks around it ask for, and those before it with a return(). A target
        that the file declares further below counts as one that is not there yet, because
        `if(NOT TARGET Core)` only keeps it from being declared twice. So does any target that decides
        whether to add a directory.
        """
        calls = self.calls()
        last = {name: index for index, name in enumerate(map(_declared_by, calls))}

        def without_guards(condition: Condition, start: int, every: bool) -> Condition:
            kind, *parts = condition
            if kind in ("and", "or"):
                return (kind, *(without_guards(part, start, every) for part in parts))
            name = re.fullmatch(r"TARGET (?:.*::)?(.+)", parts[0]) if kind == "not" else None
            return ALWAYS if name and (every or last.get(name[1], -1) > start) else condition

        result = {}
        blocks: List[Tuple[int, Condition, Condition]] = []  # Where, not the branches so far, this one
        returns: List[Tuple[int, Condition]] = []
        for index, statement in enumerate(calls):
            words = [token.value for token in statement.arguments]
            if statement.command == "if":
                blocks.append((index, ALWAYS, parse_condition(words)))
            elif statement.command in ("elseif", "else") and blocks:
                start, before, now = blocks.pop()
                blocks.append((start, ("and", before, negate(now)),
                               parse_condition(words) if statement.command == "elseif" else ALWAYS))
            elif statement.command == "endif" and blocks:
                blocks.pop()
            asked = [(start, ("and", before, now)) for start, before, now in blocks]
            if statement.command == "return" and blocks:
                returns.append((index, negate(("and", *(condition for _, condition in asked)))))
            every = statement.command in DIRECTORY_COMMANDS
            parts = [without_guards(condition, start, every) for start, condition in asked + returns]
            result[id(statement)] = ("and", *parts) if parts else ALWAYS
        return result


# Those that add directories
DIRECTORY_COMMANDS = frozenset(("add_subdirectory", "find_targets", "import_all", "import_subdirectory",
                                "targets_import_all"))


def _declared_by(statement: Statement) -> Optional[str]:
    """The name of the target that a call makes, if it does."""
    words = [strip_quotes(token.value) for token in statement.arguments]
    if statement.command in ("add_custom_target", "add_executable", "add_library"):
        return words[0] if words else None
    if statement.command in TARGET_RULES and "TARGET" in words[:-1]:
        return words[words.index("TARGET") + 1]
    return None


def parse_condition(words: List[str]) -> Condition:
    """What the arguments of if() ask for."""
    rest = words[::-1]

    def read_one() -> Condition:
        if rest and rest[-1] == "NOT":
            rest.pop()
            return negate(read_one())
        if rest and rest[-1] == "(":
            rest.pop()
            result = read_all()
            if rest:
                rest.pop()
            return result
        term = []
        while rest and rest[-1] not in ("AND", "OR", ")"):
            term.append(rest.pop())
        return ("is", " ".join(map(strip_quotes, term) if term[:1] == ["TARGET"] else term))

    def read_all() -> Condition:
        terms, operators = [read_one()], []
        while rest and rest[-1] in ("AND", "OR"):
            operators.append(rest.pop().lower())
            terms.append(read_one())
        # To CMake, AND does not come before OR. It joins the first term with the second one, the third
        # with the fourth one and so on, and then the results in the same way. (Before 3.22 it did
        # that differently for more than three terms.)
        while operators:
            pairs = list(zip(operators[::2], terms[::2], terms[1::2]))
            terms, operators = pairs + terms[2 * len(pairs):], operators[1::2]
        return terms[0]

    result = read_all()
    return ("is", " ".join(words)) if rest else result


def negate(condition: Condition) -> Condition:
    """The condition that holds whenever another one does not."""
    kind, *parts = condition
    if kind in ("and", "or"):
        return ("or" if kind == "and" else "and", *map(negate, parts))
    return ("not" if kind == "is" else "is", *parts)


def terms_of(condition: Condition) -> List[str]:
    """What a condition asks for, one by one."""
    kind, *parts = condition
    return [term for part in parts for term in terms_of(part)] if kind in ("and", "or") else parts


def evaluate(condition: Condition, known: Dict[str, bool]) -> Union[bool, str]:
    """Whether a condition holds, given some of its terms, or else one that this depends on."""
    kind, *parts = condition
    if kind in ("and", "or"):
        values = [evaluate(part, known) for part in parts]
        if (kind == "or") in values:
            return kind == "or"
        return next((value for value in values if isinstance(value, str)), kind == "and")
    return known[parts[0]] == (kind == "is") if parts[0] in known else parts[0]


# =============================================================================
# Tokenizer
# =============================================================================

class CMakeTokenizer:
    """Tokenizes CMake script content into a list of tokens.

    A token is one of: `(`, `)`, a comment, a quoted argument, or an unquoted
    argument, with the boundaries CMake's lexer gives them. To that lexer `$`,
    `{`, `}`, `<` and `>` are ordinary characters, so `Gen/${NAME}.cpp` and
    `$<TARGET_FILE:Editor>` are one unquoted argument each, and a reference
    holding whitespace splits where CMake splits it. A bracket argument
    (`[==[...]==]`) is one token, and a bracket comment (`#[[...]]`) is one
    comment token that ends at its close rather than at the end of its line.
    A token reports the line and column of its first character, also when its
    value spans lines.

    A carriage return is read as whitespace, not as part of a line ending, so
    a position holds for the text as it is given, whatever its line endings. So
    is a byte order mark at the start, which CMake skips.

    Raises:
        CMakeParseError: from tokenize, on a quoted argument, bracket argument
            or bracket comment left open at the end of the text, and on a
            backslash ending a line or the text in an unquoted argument,
            which CMake's lexer rejects.
    """

    # Characters that end an unquoted argument. CMake's `unquoted_element`
    # also excludes `"` and `\`, which open a legacy quoted segment and an
    # escape sequence instead; see _process_unquoted_argument.
    UNQUOTED_ARGUMENT_TERMINATORS = frozenset(' \t\n\r()#')

    # Characters a legacy quoted segment cannot hold. Reaching one means the
    # `"` opens a quoted argument of its own instead.
    LEGACY_SEGMENT_EXCLUDED = frozenset('\r\n()#')

    # A make-style `$(NAME)` reference, which CMake keeps in an unquoted
    # argument for legacy code.
    MAKE_VARIABLE = re.compile(r'\$\([A-Za-z0-9_]*\)')

    # The opening of a bracket argument; group 1 is its `=` run, which the
    # close has to repeat exactly.
    BRACKET_OPEN = re.compile(r'\[(=*)\[')

    def __init__(self, contents: str):
        self.contents = contents
        self.chars = list(contents)
        self.pos = 0
        self.line = 0
        self.column = 0
        self.tokens: List[Token] = []

    def tokenize(self) -> List[Token]:
        """Tokenize the entire contents and return the list of tokens."""
        if self._current_char() == '\ufeff':
            self._advance()
        while self.pos < len(self.chars):
            self._process_next()
        return self.tokens

    def _current_char(self) -> str:
        """Return the current character or empty string if at end."""
        if self.pos < len(self.chars):
            return self.chars[self.pos]
        return ''

    def _advance(self) -> None:
        """Advance position by one character."""
        self.pos += 1
        self.column += 1

    def _newline(self) -> None:
        """Handle a newline character."""
        self.pos += 1
        self.line += 1
        self.column = 0

    def _add_token(self, value: str, start_line: int, start_column: int) -> None:
        """Append a token.

        Args:
            value: The token's text exactly as written.
            start_line: 0-based line of the token's first character.
            start_column: 0-based column of the token's first character.
        """
        self.tokens.append(
            Token(value, len(self.tokens), start_line, start_column))

    def _process_next(self) -> None:
        """Process the next token from current position."""
        c = self._current_char()

        if c == '"':
            self._process_string()
        elif c == '[' and self.BRACKET_OPEN.match(self.contents, self.pos):
            self._process_bracket(self.pos, 'bracket argument')
        elif c == '#':
            self._process_comment()
        elif c in ' \t\r':
            self._advance()
        elif c == '\n':
            self._newline()
        elif c in '()':
            self._add_token(c, self.line, self.column)
            self._advance()
        elif c:
            self._process_unquoted_argument()

    def _process_unquoted_argument(self) -> None:
        """Process one unquoted argument, from its first character to its end.

        The argument runs until a character in UNQUOTED_ARGUMENT_TERMINATORS.
        Along the way an escape sequence takes the character after its
        backslash, a `$(NAME)` is taken whole, and a `"` opens a legacy quoted
        segment where one closes on the same line. A `"` that opens none ends
        the argument, and starts a quoted argument of its own.

        Raises:
            CMakeParseError: on a backslash ending a line or the text.
        """
        start_pos = self.pos
        start_line = self.line
        start_column = self.column

        while True:
            c = self._current_char()
            if not c or c in self.UNQUOTED_ARGUMENT_TERMINATORS:
                break
            if c == '\\':
                self._consume_escape()
            elif c == '"':
                if not self._consume_legacy_segment():
                    break
            elif not self._consume_make_variable():
                self._advance()

        self._add_token(self.contents[start_pos:self.pos], start_line,
                        start_column)

    def _consume_make_variable(self) -> bool:
        """Consume a `$(NAME)` starting at the current position, if one does.

        Returns:
            True when one was consumed, False when the position holds none.
        """
        make_variable = self.MAKE_VARIABLE.match(self.contents, self.pos)
        if not make_variable:
            return False
        for _ in range(make_variable.end() - self.pos):
            self._advance()
        return True

    def _escape_is_complete(self) -> bool:
        """Whether the backslash at the current position escapes a character.

        Returns:
            False when the backslash ends a line or the text. Outside a quoted
            argument CMake's escape sequence never takes a newline, so its
            lexer rejects such a backslash.
        """
        return (self.pos + 1 < len(self.chars)
                and self.chars[self.pos + 1] != '\n')

    def _consume_escape(self) -> None:
        """Consume a backslash and the character it escapes.

        Raises:
            CMakeParseError: when the backslash ends a line or the text.
        """
        if not self._escape_is_complete():
            raise CMakeParseError(
                f"Backslash ending a line outside a quoted argument at line "
                f"{self.line + 1}, column {self.column + 1}")
        self._advance()
        self._advance()

    def _consume_legacy_segment(self) -> bool:
        """Consume a `"..."` segment continuing an unquoted argument.

        CMake keeps `-DNAME="a b"` as one argument for legacy code, provided
        the quoted segment closes before any character in
        LEGACY_SEGMENT_EXCLUDED.

        Returns:
            True when the segment closed and was consumed. False when it did
            not, leaving the position on the `"`, which then opens a quoted
            argument of its own.
        """
        # No line is restored: a newline ends the scan before it is consumed.
        start_pos = self.pos
        start_column = self.column
        self._advance()
        while self._current_char() != '"':
            c = self._current_char()
            if (not c or c in self.LEGACY_SEGMENT_EXCLUDED
                    or (c == '\\' and not self._escape_is_complete())):
                self.pos = start_pos
                self.column = start_column
                return False
            if c == '\\':
                self._consume_escape()
            elif not self._consume_make_variable():
                self._advance()
        self._advance()
        return True

    def _process_string(self) -> None:
        """Process a quoted string, handling backslash escapes (e.g. \\\")."""
        start_pos = self.pos
        start_line = self.line
        start_column = self.column

        self._advance()  # Skip opening quote

        while self._current_char() and self._current_char() != '"':
            if self._current_char() == '\\':
                self._advance()  # Skip backslash
            # Not an elif: the character a backslash escapes may be a
            # newline, which still starts a line.
            if self._current_char() == '\n':
                self._newline()
            elif self._current_char():
                self._advance()

        if not self._current_char():
            raise CMakeParseError(
                f"Unterminated string starting at line {start_line + 1}, column {start_column + 1}"
            )

        self._advance()  # Skip closing quote
        value = self.contents[start_pos:self.pos]
        self._add_token(value, start_line, start_column)

    def _process_bracket(self, start_pos: int, construct: str) -> None:
        """Process a bracket argument, or the bracket of a bracket comment.

        The token runs from `start_pos` through the first `]`, `=` run, `]`
        whose run matches the opening's, newlines included. Nothing inside it
        is read: a quote, `#`, backslash or `$` there is text.

        Args:
            start_pos: Where the token starts: the current position, which
                holds the opening `[`, or for a bracket comment the `#` just
                before it on the same line.
            construct: What the bracket opens, for the error message.

        Raises:
            CMakeParseError: when the text ends before the bracket closes.
        """
        start_line = self.line
        start_column = self.column - (self.pos - start_pos)
        opening = self.BRACKET_OPEN.match(self.contents, self.pos)
        closing = ']' + opening.group(1) + ']'
        end = self.contents.find(closing, opening.end())
        if end == -1:
            raise CMakeParseError(
                f"Unterminated {construct} starting at line {start_line + 1}, "
                f"column {start_column + 1}")
        while self.pos < end + len(closing):
            if self._current_char() == '\n':
                self._newline()
            else:
                self._advance()
        self._add_token(self.contents[start_pos:self.pos], start_line,
                        start_column)

    def _process_comment(self) -> None:
        """Process a comment: a bracket comment, or `#` to the end of the line.

        A `#` directly followed by a bracket opening starts a bracket comment,
        which ends at the bracket's close, so script may follow it on the same
        line.

        Raises:
            CMakeParseError: when a bracket comment is left open at the end
                of the text.
        """
        start_pos = self.pos
        start_column = self.column

        if self.BRACKET_OPEN.match(self.contents, self.pos + 1):
            self._advance()
            self._process_bracket(start_pos, 'bracket comment')
            return

        while self._current_char() and self._current_char() != '\n':
            self._advance()

        value = self.contents[start_pos:self.pos]
        self._add_token(value, self.line, start_column)


# =============================================================================
# Parser
# =============================================================================

class CMakeParseError(Exception):
    """Raised when parsing fails."""
    pass


class CMakeParser:
    """Parses CMake tokens into statements."""

    def __init__(self, tokens: List[Token]):
        self.tokens = tokens
        self.pos = 0

    def parse(self) -> List[Statement]:
        """Parse all statements from the token list."""
        statements: List[Statement] = []

        while self.pos < len(self.tokens):
            token = self._next_noncomment()
            if token is None:
                break

            statement = self._parse_statement(token)
            statements.append(statement)

        return statements

    def _next_noncomment(self) -> Optional[Token]:
        """Get the next non-comment token, or None if at end."""
        while self.pos < len(self.tokens):
            token = self.tokens[self.pos]
            self.pos += 1
            if not token.value.startswith('#'):
                return token
        return None

    def _parse_statement(self, name_token: Token) -> Statement:
        """Parse a single statement starting with the given name token.

        The statement closes at the `)` matching its `(`. A parenthesized
        group inside it, as in `if((A) OR B)`, stays among the arguments, its
        `(` and `)` argument tokens of their own, as CMake passes them.

        Args:
            name_token: The command name, already consumed.

        Returns:
            The statement, its `paren_close` the `)` matching its `(`.

        Raises:
            CMakeParseError: when no `(` follows the name, or the tokens end
                before the statement closes.
        """
        paren_open = self._next_noncomment()
        if paren_open is None or paren_open.value != '(':
            raise CMakeParseError(
                f"Expected '(' after '{name_token.value}' at line {name_token.line + 1}"
            )

        arguments: List[Token] = []
        depth = 0
        while True:
            token = self._next_noncomment()
            if token is None:
                raise CMakeParseError(
                    f"Unexpected end of file in statement '{name_token.value}'"
                )
            if token.value == ')':
                if depth == 0:
                    break
                depth -= 1
            elif token.value == '(':
                depth += 1
            arguments.append(token)

        return Statement(name_token, paren_open, arguments, token)


# =============================================================================
# Argument Parsing Utilities
# =============================================================================

# Words that open a platform bucket inside a filtered list. The model is
# additive: a bucket applies only on the platform it names, and DEFAULT applies
# on every platform none of the others named. None of these is a path, which is
# the whole reason this parser has to know them -- a consumer that took them for
# filenames would report each as a missing file and, following its own advice,
# delete the sentinel and silently change which sources compile.
PLATFORM_SENTINELS = frozenset({
    'WINDOWS', 'LINUX', 'MACOS', 'ANDROID', 'EMSCRIPTEN', 'DEFAULT',
})

# Words that open a visibility group. The rules accept only PUBLIC and PRIVATE;
# INTERFACE is carried so that a stray one reads as a group rather than a file.
VISIBILITY_KEYWORDS = frozenset({'PUBLIC', 'PRIVATE', 'INTERFACE'})

# Escapes the token that follows, for a value that is spelled like a platform
# sentinel or a visibility keyword (`DEFINITIONS PUBLIC LITERAL WINDOWS`
# defines WINDOWS).
LITERAL_KEYWORD = 'LITERAL'


# Words that may stand in keyword position inside a value list without opening
# a new keyword.
VALUE_LIST_WORDS = PLATFORM_SENTINELS | VISIBILITY_KEYWORDS | {LITERAL_KEYWORD}

# Multi-value keywords whose values are legitimately upper case -- macro names,
# CMake property names, test labels and program arguments all are. Inside these
# the shape test cannot tell a value from a keyword, so the value wins.
FREE_FORM_MULTI_VALUE = frozenset({
    'DEFINITIONS', 'PROPERTIES', 'LABELS', 'ARGS',
})


# Key under which parse_arguments files the keywords it did not recognize.
UNKNOWN_KEYWORDS_KEY = '__unknown_keywords__'

# A token in keyword position that looks like a keyword: upper case, digits and
# underscores, at least two characters. Used only to tell an unrecognized
# KEYWORD from a stray value, which decides whether the tokens after it are
# swallowed as that keyword's values or reported one by one.
_KEYWORD_SHAPE = re.compile(r'^[A-Z][A-Z0-9_]+$')


def names_unknown_keyword(
    value: str,
    open_keyword: Optional[str],
    free_form_multi_value: FrozenSet[str] = FREE_FORM_MULTI_VALUE
) -> bool:
    """Whether a token inside a value list opens a keyword of its own.

    cmake_parse_arguments folds a keyword it was not told of, and the values
    after it, into the list that was open, so a consumer would read that
    keyword's name as a value -- a file to look for, a dependency to drop.
    parse_arguments, find_value_tokens and cmake_regenerate's DEPENDENCIES
    range therefore read a keyword-shaped token there as opening a block
    that belongs to no known keyword.

    Args:
        value: The token's value, quoting removed.
        open_keyword: The keyword whose values are being read, or None when
            none is.
        free_form_multi_value: Keywords whose values may themselves be upper
            case, so that inside their lists no token is taken for a keyword.

    Returns:
        True when `value` is keyword-shaped -- upper case, digits and
        underscores, two characters or more -- outside a free-form list, and
        is not one of the VALUE_LIST_WORDS a list holds itself. A rule
        keyword's own name passes too, so a caller that must tell the two
        apart checks for one first. False when no list is open.
    """
    return (open_keyword is not None
            and open_keyword not in free_form_multi_value
            and value not in VALUE_LIST_WORDS
            and bool(_KEYWORD_SHAPE.match(value)))


def parse_arguments(
    arguments: List[Token],
    flags: List[str],
    single_value: List[str],
    multi_value: List[str],
    strict: bool = True,
    free_form_multi_value: FrozenSet[str] = FREE_FORM_MULTI_VALUE
) -> Dict[str, Union[bool, List[Token]]]:
    """
    Parse CMake-style arguments into a dictionary.

    Args:
        arguments: List of argument tokens
        flags: Keywords that act as boolean flags (no value)
        single_value: Keywords that take a single value
        multi_value: Keywords that take multiple values
        strict: Raise on a keyword none of the three lists names. When False,
            such a keyword is recorded under UNKNOWN_KEYWORDS_KEY and its
            values are absorbed with it, so they are never mistaken for another
            keyword's. False is what a read-only consumer wants: a Targets
            release adding a keyword should cost a warning, not every result.
        free_form_multi_value: Multi-value keywords whose values may themselves
            be upper case, where the shape test below cannot tell a value from
            a keyword and the value must win.

    Returns:
        Dictionary mapping keywords to their values (bool for flags, List[Token]
        otherwise). Under UNKNOWN_KEYWORDS_KEY, the unrecognized keyword tokens.

    Raises:
        CMakeParseError: in strict mode, on an argument that is neither a known
            keyword nor a value belonging to one.
    """
    results: Dict[str, Union[bool, List[Token]]] = {}
    current_keyword: Optional[str] = None
    is_multi = False
    # Values of an unrecognized keyword go nowhere: keeping them would mean a
    # consumer treats them as whatever keyword preceded it.
    discarding = False
    literal_pending = False

    def record_unknown(token: Token) -> None:
        if strict:
            raise CMakeParseError(
                f"Unexpected argument '{token.value}' at line {token.line + 1}, column {token.column + 1}"
            )
        unknown = results.setdefault(UNKNOWN_KEYWORDS_KEY, [])
        if isinstance(unknown, list):
            unknown.append(token)

    for arg in arguments:
        if literal_pending:
            # LITERAL escapes exactly one token, whatever it looks like, so the
            # shape test below must not see it.
            literal_pending = False
            bucket = results.setdefault(current_keyword, [])
            if isinstance(bucket, list):
                bucket.append(arg)
        elif arg.value in flags:
            results[arg.value] = True
            current_keyword = None
            discarding = False
        elif arg.value in single_value:
            current_keyword = arg.value
            is_multi = False
            discarding = False
        elif arg.value in multi_value:
            current_keyword = arg.value
            is_multi = True
            discarding = False
        elif current_keyword is None and not discarding:
            record_unknown(arg)
            # Only a keyword-shaped token owns the values that follow it. A
            # stray value owns nothing, so the next token is judged afresh.
            discarding = bool(_KEYWORD_SHAPE.match(arg.value))
        elif discarding:
            continue
        elif is_multi and names_unknown_keyword(
                strip_quotes(arg.value), current_keyword,
                free_form_multi_value):
            # An unrecognized keyword opening a block after a multi-value
            # one. cmake_parse_arguments folds such a keyword and its values
            # into the open list, so a consumer reads the keyword's own name as
            # a file name, finds no such file, and deletes the declaration.
            record_unknown(arg)
            discarding = True
        else:
            bucket = results.setdefault(current_keyword, [])
            if isinstance(bucket, list):
                bucket.append(arg)
            if strip_quotes(arg.value) == LITERAL_KEYWORD and is_multi:
                literal_pending = True
            if not is_multi:
                current_keyword = None

    return results


# A whole bracket argument: group 1 is its `=` run, group 2 its content.
_BRACKET_ARGUMENT = re.compile(r'\[(=*)\[(.*)\]\1\]', re.DOTALL)


def strip_quotes(s: str) -> str:
    """Remove the quoting from one argument as written.

    A quoted argument loses its surrounding `"`. A bracket argument loses its
    brackets and the newline directly after its opening one, which CMake
    drops too; the rest of its content is literal to CMake and comes back as
    written. Escapes in a quoted or unquoted argument are not processed, so a
    value holding a backslash may not be the one CMake reads; a consumer that
    needs the exact value declines it, as read_as_spelled says, rather than
    unescaping it.

    Args:
        s: One argument token's value, as the tokenizer gives it.

    Returns:
        The argument's value, or `s` unchanged when it is neither quoted nor a
        bracket argument. A value may itself be spelled like a quoted or
        bracket argument, so this runs once, where a token is read, and never
        on a value it returned.
    """
    if s and s[0] == '"' and s[-1] == '"':
        return s[1:-1]
    bracket = _BRACKET_ARGUMENT.fullmatch(s)
    if bracket:
        content = bracket.group(2)
        return content[1:] if content.startswith('\n') else content
    return s


def read_as_spelled(value: str) -> bool:
    """Whether a tool may take an argument's value to mean its spelling.

    A value holding none of `$`, a backslash, `;`, `<` or `>` means its
    spelling to CMake, however it was quoted. One holding any of them may not:
    a `$` may open a reference only CMake can expand, a backslash an escape
    CMake decodes in a quoted or unquoted argument (`Gen\\ Src` is `Gen Src`),
    a `;` separates the elements of a list, and a `>` can end a generator
    expression that blanks split into several arguments. A bracket argument
    takes its `$` and backslashes literally, but the quoting is gone by the
    time a value is read, so it is declined all the same. A tool declines to
    judge a value this returns False for rather than reading its spelling.

    Args:
        value: One argument's value, its quoting already removed, as
            strip_quotes returns it.

    Returns:
        True when `value` holds none of these characters.
    """
    return not any(character in value for character in '$\\;<>')


def names_rule(entry: str) -> bool:
    """Whether an entry of a file list can be the name of a rule that makes files.

    The rules take an entry without an extension and without a folder for one, unless a file has
    that name, and so they do with a label such as `MyProject::Shaders::Compiled`.
    """
    return "::" in entry or not any(character in entry for character in "./\\<>")


# Variables that name the directory of the CMakeLists.txt they are written in.
# CMAKE_CURRENT_SOURCE_DIR does so only in a file add_subdirectory reached,
# not in one include() pulled in; every CMakeLists.txt is the former.
LIST_DIRECTORY_VARIABLES = (
    "${CMAKE_CURRENT_LIST_DIR}",
    "${CMAKE_CURRENT_SOURCE_DIR}",
)


def resolve_list_directory(cmake_lists_dir: Path,
                           value: str) -> Optional[Path]:
    """Resolve a directory argument the way the Targets rules do.

    A relative argument is taken from `cmake_lists_dir`, as cpp_target takes
    a relative HEADER_DIR or SOURCE_DIR from CMAKE_CURRENT_LIST_DIR, and an
    absolute one is kept as written.

    Args:
        cmake_lists_dir: Directory of the CMakeLists.txt the argument is
            written in.
        value: The argument's value, its quoting already removed, as
            CppTarget holds it; it is not unquoted again.
            A leading entry of LIST_DIRECTORY_VARIABLES, alone or followed by
            `/` and a path, names `cmake_lists_dir`, however it was quoted:
            a bracket argument spelling one, which CMake reads literally, is
            expanded too, since the quoting is gone. An empty one names
            `cmake_lists_dir` too; cpp_target reads an empty HEADER_DIR or
            SOURCE_DIR as unset, which a caller resolves by passing the
            default instead.

    Returns:
        The directory, not normalized and not checked to exist. None when what
        remains once a leading variable is expanded is not read_as_spelled:
        it holds a `$` -- another variable, `$ENV{}`, `$CACHE{}` or a
        generator expression -- whose value only a configure or a build
        knows, a backslash escape, or a `;`.
    """
    path = value
    for variable in LIST_DIRECTORY_VARIABLES:
        if path == variable or path.startswith(variable + "/"):
            path = path[len(variable):].lstrip("/") or "."
            break
    if not read_as_spelled(path):
        return None
    return cmake_lists_dir / path


# Values of HEADER_DIR that this tool cannot know, for which resolve_list_directory gives None. The
# second one stands for a default folder that does not exist, although files in it are listed.
UNKNOWN_DIRECTORY = "$"
NO_HEADER_FOLDER = "$Include"


def _statements_with_includes(path: Path, directory: Path,
                              seen: Set[Path]) -> "List[tuple[Statement, Path]]":
    """The statements of a file and of those that it includes by path, each with its file.

    Args:
        path: The file.
        directory: Directory of the CMakeLists.txt, which relative paths are taken from.
        seen: The files so far, which are not read again.

    Raises:
        OSError, CMakeParseError: when a file cannot be read.
    """
    seen.add(path)
    result = []
    for statement in parse(read_cmake_file(path)).statements:
        result.append((statement, path))
        if statement.command == "include" and statement.arguments:
            value = strip_quotes(statement.arguments[0].value)
            other = _known_path(value, directory, path)
            if other is not None and os.path.isfile(other) and other not in seen:
                result += _statements_with_includes(other, directory, seen)
    return result


def _known_path(value: str, directory: Path, path: Path) -> Optional[Path]:
    """The path that an argument in a file names, or None when only CMake knows it.

    Args:
        value: The argument, its quoting removed.
        directory: Directory of the CMakeLists.txt that includes the file, or is the file. It has
            the project() call, too.
        path: The file.
    """
    for variable, folder in (("${CMAKE_CURRENT_LIST_DIR}", path.parent),
                             ("${CMAKE_CURRENT_SOURCE_DIR}", directory),
                             ("${PROJECT_SOURCE_DIR}", directory)):
        if value == variable or value.startswith(variable + "/"):
            value = f"{folder.as_posix()}{value[len(variable):]}"
            break
    return directory / value if read_as_spelled(value) else None


@functools.lru_cache(maxsize=None)
def _project_in(directory: Path) -> Optional[Project]:
    """The project whose project() call is in the CMakeLists.txt of a directory.

    The call can also be in a file that this one includes. A CMakeLists.txt that cannot be read
    counts as one whose settings are not known.
    """
    path = directory / "CMakeLists.txt"
    if not path.is_file():
        return None
    try:
        statements = _statements_with_includes(path, directory, set())
    except (OSError, CMakeParseError):
        return Project(directory, None, None, UNKNOWN_DIRECTORY)
    names = [strip_quotes(statement.arguments[0].value) for statement, _ in statements
             if statement.command == "project" and statement.arguments]
    if not names:
        return None
    settings = {}
    for statement, file in statements:
        values = [strip_quotes(token.value) for token in statement.arguments]
        for key in ("SOURCE_ROOT", "HEADER_DIR"):
            if statement.command == "targets_configure" and key in values[:-1]:
                settings.setdefault(key, (values[values.index(key) + 1], file))
    source_root = directory / "Source"
    if "SOURCE_ROOT" in settings:
        value, file = settings["SOURCE_ROOT"]
        source_root = _known_path(value, directory, file)
    header_dir = None
    if "HEADER_DIR" in settings:
        header_dir, file = settings["HEADER_DIR"]
        if "$" in header_dir:
            known = _known_path(header_dir, directory, file)
            header_dir = known.as_posix() if known else UNKNOWN_DIRECTORY
    return Project(directory, names[0] if read_as_spelled(names[0]) else None, source_root, header_dir)


def project_of(cmake_lists_dir: Path) -> Optional[Project]:
    """The project around a directory, or None if no CMakeLists.txt there or above has one."""
    directory = Path(os.path.abspath(cmake_lists_dir))
    return next(filter(None, map(_project_in, (directory, *directory.parents))), None)


def add_project_settings(targets: "List[Union[CppTarget, FlatbuffersCppTarget]]",
                         cmake_lists_dir: Path) -> None:
    """Tell the targets of a CMakeLists.txt their project, and the libraries its HEADER_DIR.

    The project can also set that where this tool does not look, such as in a macro. If a library
    lists headers, but there is no folder with the name of the default, it is therefore unknown.
    """
    project = project_of(cmake_lists_dir)
    for target in targets:
        target.project = project
        if isinstance(target, CppTarget) and target.headers and not target.header_dir:
            target.header_dir = project.header_dir if project else None
            if (target.header_dir is None and not (cmake_lists_dir / "Include").is_dir()
                    and any(read_as_spelled(entry) and not names_rule(entry)
                            for entry in target.headers)):
                target.header_dir = NO_HEADER_FOLDER


def resolve_entry(entry: str, directory: Optional[Path], cmake_lists_dir: Path) -> Optional[Path]:
    """The path of an entry of a file list.

    Args:
        entry: The entry, its quoting removed.
        directory: The HEADER_DIR or SOURCE_DIR of its list, or None when only CMake knows it.
        cmake_lists_dir: Directory of the CMakeLists.txt.

    Returns:
        The path, or None when only CMake can tell it.
    """
    if entry.startswith(tuple(variable + "/" for variable in LIST_DIRECTORY_VARIABLES)):
        return resolve_list_directory(cmake_lists_dir, entry)
    if directory is None or not read_as_spelled(entry):
        return None
    return directory / entry


def parse_filtered_list(
    tokens: List[Token],
    platforms: "Optional[Dict[str, Set[str]]]" = None
) -> "tuple[List[str], List[str]]":
    """Split one filtered list into its public and private values.

    Handles the three things that make these lists more than a flat sequence:
    `PUBLIC`/`PRIVATE`/`INTERFACE` open visibility groups, the platform
    sentinels open buckets within a group, and `LITERAL` escapes the next
    token. Sentinels are dropped rather than reported, so every platform's
    entries end up in the returned lists: a caller deciding whether a
    dependency is justified wants the union, since a source compiled only on
    Windows still justifies the dependency its includes reach.

    Values appearing before any visibility keyword are private. That covers
    both the deprecated bare list on a library and `cpp_binary` / `cpp_test`,
    which take plain lists. Targets up to 0.15 accepted PRIVATE there as well.

    A bracket argument is unwrapped by strip_quotes like a quoted one, so
    `[[WINDOWS]]` is the sentinel and `[[a b.cpp]]` the entry `a b.cpp`, as
    they are to Targets.

    @param tokens Tokens of one keyword's value list, sentinels included.
    @param platforms Gets the sentinels that each value stands below, with ''
        for a value that is for all platforms.
    @return A (public, private) pair of value lists, quoting removed.
    """
    public: List[str] = []
    private: List[str] = []
    current = private
    platform = ''
    literal_next = False

    def add(value: str) -> None:
        # One entry may legitimately appear in several platform buckets --
        # ANDROID and LINUX commonly share a source. Flattening the buckets
        # would then yield it twice, which reads downstream as two separate
        # declarations of the same file.
        if value not in current:
            current.append(value)
        if platforms is not None:
            platforms.setdefault(value, set()).add(platform)

    for token in tokens:
        # Quoting is transparent to CMake, so `"WINDOWS"` reaches Targets as
        # the sentinel and never as a file of that name.
        value = strip_quotes(token.value)
        if literal_next:
            add(value)
            literal_next = False
        elif value == LITERAL_KEYWORD:
            literal_next = True
        elif value in VISIBILITY_KEYWORDS:
            current = public if value in ('PUBLIC', 'INTERFACE') else private
            platform = ''
        elif value in PLATFORM_SENTINELS:
            platform = value
        else:
            add(value)

    return public, private


# =============================================================================
# Target Parsing
# =============================================================================

# The keywords of the C++ rules (cmake/core/cpp_target.cmake). cpp_test takes
# every one of these and adds its own; keeping the full signature is what stops
# a test-only multi-value keyword swallowing the keyword after it. Every script
# here reads its keywords from these lists, so change them along with the rules.
CPP_TARGET_FLAGS = [
    "STATIC", "SHARED", "UNITY_BUILD", "INSTALL", "EXPORT_HEADER",
    "WINDOWS_EXPORT_ALL_SYMBOLS", "WERROR", "LTO",
    "INTERFACE", "OBJECT", "NO_DEFAULT_FLAGS", "NO_LTO", "NO_WERROR", "NO_PIC",
]
CPP_TARGET_SINGLE_VALUE = [
    "TYPE", "TARGET", "EXPORT", "FOLDER", "SOURCE_DIR", "HEADER_DIR",
    "WORKING_DIRECTORY", "COMMAND_ARGUMENTS", "CXX_STANDARD", "VERSION",
    "SOVERSION", "UNITY_BUILD_BATCH_SIZE", "NAMESPACE_ROOT", "WARNINGS",
]
CPP_TARGET_MULTI_VALUE = [
    "SOURCES", "HEADERS", "INCLUDES", "DEFINITIONS", "DEPENDENCIES",
    "COPTS", "LINKOPTS", "DATA", "PROPERTIES", "PRECOMPILE_HEADERS",
    "SANITIZERS", "COMPILE_FEATURES",
]

# cpp_test additions (cmake/core/cpp_test.cmake).
CPP_TEST_FLAGS = CPP_TARGET_FLAGS + ["ALLOW_NO_TESTS", "NO_MAIN"]
CPP_TEST_SINGLE_VALUE = CPP_TARGET_SINGLE_VALUE + ["SIZE", "TIMEOUT", "FRAMEWORK"]
CPP_TEST_MULTI_VALUE = CPP_TARGET_MULTI_VALUE + ["LABELS", "ARGS"]

# flatbuffer_cpp_library (cmake/codegen/flatbuffer_cpp_library.cmake). It shares
# no keywords with cpp_target, so it needs its own transcription.
FLATBUFFER_FLAGS = ["VERBOSE"]
FLATBUFFER_SINGLE_VALUE = [
    "TARGET", "SCHEMA_ROOT_DIR", "INCLUDE_PREFIX", "BINARY_SCHEMAS_DIR",
]
FLATBUFFER_MULTI_VALUE = ["SCHEMAS", "DEPENDENCIES", "FLAGS", "BINARY_SCHEMA_FLAGS"]


def parse_cpp_target(
    cls: type,
    cmake_lists_path: str,
    statement: Statement,
    strict: bool = False
) -> CppTarget:
    """
    Parse a cpp_binary(), cpp_library() or cpp_test() statement.

    Args:
        cls: The class to instantiate (CppBinary, CppLibrary or CppTest)
        cmake_lists_path: Path to the CMakeLists.txt directory
        statement: The parsed statement
        strict: Forwarded to parse_arguments. Defaults to False so an
            unrecognized keyword warns rather than aborting the caller's whole
            run; the tools built on this are read-only reporters.

    Returns:
        A CppBinary, CppLibrary or CppTest instance

    Raises:
        CMakeParseError: when TARGET is absent, or in strict mode on an
            unrecognized keyword.
    """
    is_test = cls is CppTest
    args = parse_arguments(
        statement.arguments,
        flags=CPP_TEST_FLAGS if is_test else CPP_TARGET_FLAGS,
        single_value=CPP_TEST_SINGLE_VALUE if is_test else CPP_TARGET_SINGLE_VALUE,
        multi_value=CPP_TEST_MULTI_VALUE if is_test else CPP_TARGET_MULTI_VALUE,
        strict=strict,
    )

    target_tokens = args.get('TARGET')
    if not target_tokens or not isinstance(target_tokens, list):
        raise CMakeParseError(
            f"Missing TARGET in {statement.name.value} at line {statement.name.line + 1}"
        )
    target = strip_quotes(target_tokens[0].value)

    # SOURCES carries both halves of the file list. `HEADERS` is the deprecated
    # spelling of SOURCES PUBLIC and is merged into the public half rather than
    # kept apart, because it means exactly the same thing to every consumer.
    source_tokens = args.get('SOURCES', [])
    platforms: Dict[str, Set[str]] = {}
    public_files, private_files = parse_filtered_list(
        source_tokens if isinstance(source_tokens, list) else [], platforms)
    header_tokens = args.get('HEADERS', [])
    if isinstance(header_tokens, list):
        # Every entry is public whatever its position: HEADERS *is* the public
        # group, so it carries no visibility keyword to sort its values by.
        grouped, ungrouped = parse_filtered_list(header_tokens, platforms)
        public_files = public_files + ungrouped + grouped

    deps_tokens = args.get('DEPENDENCIES', [])
    public_deps, private_deps = parse_filtered_list(
        deps_tokens if isinstance(deps_tokens, list) else [])

    def _single(keyword: str) -> Optional[str]:
        value = args.get(keyword)
        if isinstance(value, list) and value:
            return strip_quotes(value[0].value)
        return None

    unknown = args.get(UNKNOWN_KEYWORDS_KEY, [])
    unknown_names = [tok.value for tok in unknown] if isinstance(unknown, list) else []

    precompiled = []
    group = 'private'
    for token in args.get('PRECOMPILE_HEADERS', []):
        value = strip_quotes(token.value)
        if value in VISIBILITY_KEYWORDS:
            group = 'private' if value == 'PRIVATE' else 'public'
        elif value not in PLATFORM_SENTINELS and value != LITERAL_KEYWORD:
            precompiled.append((group, value))

    data_tokens = args.get('DATA', [])
    data_public, data = parse_filtered_list(data_tokens if isinstance(data_tokens, list) else [])
    folder_tokens = args.get('INCLUDES', [])
    public_folders, folders = parse_filtered_list(
        folder_tokens if isinstance(folder_tokens, list) else [])

    return cls(
        cmake_lists_path=cmake_lists_path,
        target=target,
        sources=private_files,
        headers=public_files,
        public_dependencies=public_deps,
        private_dependencies=private_deps,
        working_directory=_single('WORKING_DIRECTORY'),
        statement=statement,
        header_dir=_single('HEADER_DIR'),
        source_dir=_single('SOURCE_DIR'),
        unknown_keywords=unknown_names,
        precompiled=precompiled,
        data=data_public + data,
        namespace_root=_single('NAMESPACE_ROOT'),
        export_header=bool(args.get('EXPORT_HEADER')),
        includes=public_folders + folders,
        platforms=platforms,
    )


def parse_flatbuffer_cpp_library(
    cmake_lists_path: str,
    statement: Statement
) -> FlatbuffersCppTarget:
    """
    Parse a flatbuffer_cpp_library() statement.

    Args:
        cmake_lists_path: Path to the CMakeLists.txt directory
        statement: The parsed statement

    Returns:
        A FlatbuffersCppTarget instance, carrying any keyword this parser does
        not know under `unknown_keywords`.

    Raises:
        CMakeParseError: when TARGET is absent.
    """
    args = parse_arguments(
        statement.arguments,
        flags=FLATBUFFER_FLAGS,
        single_value=FLATBUFFER_SINGLE_VALUE,
        multi_value=FLATBUFFER_MULTI_VALUE,
        strict=False
    )

    target_tokens = args.get('TARGET')
    if not target_tokens or not isinstance(target_tokens, list):
        raise CMakeParseError(
            f"Missing TARGET in flatbuffer_cpp_library at line {statement.name.line + 1}"
        )
    target = strip_quotes(target_tokens[0].value)

    schemas = args.get('SCHEMAS', [])
    dependencies = args.get('DEPENDENCIES', [])
    unknown = args.get(UNKNOWN_KEYWORDS_KEY, [])
    schema_root = args.get('SCHEMA_ROOT_DIR')
    include_prefix = args.get('INCLUDE_PREFIX')

    return FlatbuffersCppTarget(
        cmake_lists_path=cmake_lists_path,
        target=target,
        schemas=[strip_quotes(s.value) for s in schemas] if isinstance(schemas, list) else [],
        dependencies=[strip_quotes(d.value) for d in dependencies] if isinstance(dependencies, list) else [],
        statement=statement,
        unknown_keywords=[tok.value for tok in unknown] if isinstance(unknown, list) else [],
        schema_root=strip_quotes(schema_root[0].value) if schema_root else None,
        include_prefix=strip_quotes(include_prefix[0].value) if include_prefix else "",
    )


GENRULE_FLAGS = ["LOCAL", "DEPFILE", "CACHEABLE", "ALL"]
GENRULE_SINGLE_VALUE = ["TARGET", "WORKING_DIRECTORY"]
GENRULE_MULTI_VALUE = [
    "TOOL", "INPUTS", "FOR_EACH", "OUTPUTS", "OUTPUT_DIRECTORIES", "BYPRODUCTS", "ARGUMENTS",
    "ENVIRONMENT", "DEPENDENCIES",
]


def parse_genrule(statement: Statement) -> GeneratedFiles:
    """Parse a genrule() or targets_codegen() statement.

    An output that only CMake can name is left out, and the result is then not complete: one that
    holds a reference, and one that is named after a file under FOR_EACH that is one, or that
    another rule makes.

    Raises:
        CMakeParseError: when TARGET is absent.
    """
    args = parse_arguments(statement.arguments, GENRULE_FLAGS, GENRULE_SINGLE_VALUE,
                           GENRULE_MULTI_VALUE, strict=False)

    def values(keyword: str) -> List[str]:
        found = [strip_quotes(token.value) for token in args.get(keyword) or []]
        return [value for value in found if value not in PLATFORM_SENTINELS]

    if not values("TARGET"):
        raise CMakeParseError(
            f"Missing TARGET in {statement.name.value} at line {statement.name.line + 1}")
    outputs = []
    complete = not (values("OUTPUT_DIRECTORIES") or args.get(UNKNOWN_KEYWORDS_KEY)
                    or any(names_rule(item) for item in values("FOR_EACH")))
    for item in values("FOR_EACH") or [None]:
        for output in values("OUTPUTS") + values("BYPRODUCTS"):
            if item is not None:
                folder, _, name = item.rpartition("/")
                for word, value in (("NAME", name), ("STEM", name.rpartition(".")[0] or name),
                                    ("DIRECTORY", folder)):
                    output = output.replace(f"<{word}>", value)
            if output.startswith("${CMAKE_CURRENT_BINARY_DIR}/"):
                output = output[len("${CMAKE_CURRENT_BINARY_DIR}/"):]
            if read_as_spelled(output):
                outputs.append(output.lstrip("/"))
            else:
                complete = False
    return GeneratedFiles(values("TARGET")[0], outputs, complete)


# Every keyword the rules above define. In a value list a token matching one of
# these opens the next keyword instead of continuing the list, which is what
# bounds a keyword's values when walking a statement token by token.
ALL_RULE_KEYWORDS = frozenset(
    CPP_TEST_FLAGS + CPP_TEST_SINGLE_VALUE + CPP_TEST_MULTI_VALUE
    + FLATBUFFER_FLAGS + FLATBUFFER_SINGLE_VALUE + FLATBUFFER_MULTI_VALUE
)


def find_value_tokens(
    statement: Statement,
    keywords: Iterable[str],
    values: Set[str],
    visibility: Optional[str] = None
) -> List[Token]:
    """Locate the tokens under `keywords` that carry one of `values`.

    A caller that wants to edit one entry of a file list needs that entry's
    position, which the flattened lists on a parsed target cannot give: they
    have dropped the sentinels and merged the platform buckets. Walking the
    statement's own tokens keeps every entry addressable.

    Args:
        statement: The statement whose arguments to walk.
        keywords: Keywords whose value lists are searched. Others are walked
            but never matched, so a value shared with an unsearched keyword --
            the same name under SOURCES and DATA -- yields only the searched
            one. The block of a keyword this parser does not know belongs to
            no keyword, so nothing inside one is ever matched.
        values: Entry values to match, quotes already stripped.
        visibility: 'public', 'private', or None for either. The two halves of
            a file list resolve against different directories, so one spelling
            can name two different files and a caller acting on one half must
            not reach the other.

    Returns:
        The matching tokens in call order, each preceded by the LITERAL that
        escapes it where one does, since a LITERAL left without its value would
        escape whatever token came to follow it. Empty when nothing matches.
    """
    targeted = frozenset(keywords)
    found: List[Token] = []
    current: Optional[str] = None
    group = 'private'
    literal_token: Optional[Token] = None

    def searched() -> bool:
        return current in targeted and visibility in (None, group)

    for arg in statement.arguments:
        # Quoting is transparent to CMake, so a quoted sentinel is still a
        # sentinel and a quoted keyword still opens its block.
        value = strip_quotes(arg.value)
        if literal_token is not None:
            if searched() and value in values:
                found.append(literal_token)
                found.append(arg)
            literal_token = None
        elif value in ALL_RULE_KEYWORDS:
            current = value
            # HEADERS is itself the public group, so it carries no visibility
            # word to sort its entries by. Everywhere else an entry ahead of
            # the first one is private.
            group = 'public' if value == 'HEADERS' else 'private'
        elif value == LITERAL_KEYWORD and current is not None:
            literal_token = arg
        elif value in VISIBILITY_KEYWORDS:
            if current != 'HEADERS':
                group = 'public' if value in ('PUBLIC', 'INTERFACE') else 'private'
        elif value in PLATFORM_SENTINELS:
            continue
        elif names_unknown_keyword(value, current):
            # A keyword this parser does not know. Its values belong to it and
            # not to the list that was open, so the block is left alone.
            current = None
        elif searched() and value in values:
            found.append(arg)

    return found


# =============================================================================
# Files and Output of the Scripts
# =============================================================================

def read_cmake_file(path: Path) -> str:
    """The text of a CMake file with its own line endings.

    Bytes that are not UTF-8, such as those of a comment in Latin-1, survive write_cmake_file.
    """
    return path.read_bytes().decode("utf-8", "surrogateescape")


def write_cmake_file(path: Path, text: str) -> None:
    """Write a text that read_cmake_file gave, with the changes to it."""
    path.write_bytes(text.encode("utf-8", "surrogateescape"))


def escape_unprintable_output() -> None:
    """Let print() escape what the console cannot show, instead of ending the script."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")


# =============================================================================
# High-Level API
# =============================================================================

# What git writes into a file that two branches have changed at the same place
CONFLICT_RE = re.compile(r'^<{7} .*?^={7}\r?$.*?^>{7} ', re.MULTILINE | re.DOTALL)


def tokenize(contents: str) -> List[Token]:
    """Tokenize a CMake script string.

    Args:
        contents: The script.

    Returns:
        Its tokens, comments included, in order.

    Raises:
        CMakeParseError: on text CMake's lexer rejects, as CMakeTokenizer
            lists it, and on a merge conflict, whose marks can look like
            arguments.
    """
    conflict = CONFLICT_RE.search(contents)
    if conflict:
        line = contents.count('\n', 0, conflict.start()) + 1
        raise CMakeParseError(f"Unresolved merge conflict at line {line}")
    return CMakeTokenizer(contents).tokenize()


def parse(contents: str) -> CMakeScript:
    """Parse a CMake script string into tokens and statements.

    Args:
        contents: The script.

    Returns:
        Its tokens and its statements.

    Raises:
        CMakeParseError: on text tokenize rejects, and on a statement with no
            `(` after its name or with no `)` matching its `(`.
    """
    tokens = tokenize(contents)
    parser = CMakeParser(tokens)
    statements = parser.parse()
    return CMakeScript(tokens=tokens, statements=statements)


def parse_targets(
    contents: Union[str, CMakeScript],
    cmake_lists_path: str = "",
    unreadable: "Optional[List[CMakeParseError]]" = None
) -> List[Union[CppBinary, CppLibrary, FlatbuffersCppTarget]]:
    """
    Parse a CMake script and extract all C++ targets.

    Args:
        contents: The CMake script content, or what parse() makes of it
        cmake_lists_path: Path to the CMakeLists.txt directory
        unreadable: Gets an error for each call that says too little about its target, such as
            cpp_binary(${arguments}). Without this, the first one is raised.

    Returns:
        List of parsed targets (CppBinary, CppLibrary, or FlatbuffersCppTarget), without those that
        a function or macro of the script declares
    """
    targets = []
    script = parse(contents) if isinstance(contents, str) else contents
    for statement in script.calls():
        try:
            target = parse_target(cmake_lists_path, statement)
        except CMakeParseError as error:
            if unreadable is None:
                raise
            unreadable.append(error)
            continue
        if target is not None:
            targets.append(target)
    return targets


CPP_RULES = {'cpp_library': CppLibrary, 'cpp_binary': CppBinary, 'cpp_test': CppTest}
# The rules whose TARGET is a new one
TARGET_RULES = {*CPP_RULES, 'cpp_target', 'embed_binary', 'flatbuffer_cpp_library', 'genrule',
                'grpc_cpp_library', 'protobuf_cpp_library', 'targets_codegen'}


def parse_target(cmake_lists_path: str,
                 statement: Statement) -> Optional[Union[CppTarget, FlatbuffersCppTarget]]:
    """Parse the call of a rule that makes a C++ target. None for any other statement.

    Raises:
        CMakeParseError: when TARGET is absent.
    """
    if statement.command in CPP_RULES:
        return parse_cpp_target(CPP_RULES[statement.command], cmake_lists_path, statement)
    if statement.command == 'cpp_target':  # The older name of two rules
        kinds = [strip_quotes(token.value) for token in statement.arguments]
        return parse_cpp_target(CppBinary if 'EXECUTABLE' in kinds else CppLibrary,
                                cmake_lists_path, statement)
    if statement.command == 'flatbuffer_cpp_library':
        return parse_flatbuffer_cpp_library(cmake_lists_path, statement)
    return None
