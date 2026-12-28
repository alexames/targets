# Helpers for filtering argument lists by build platform. Used by cpp_target to support
# platform-conditional SOURCES, HEADERS, INCLUDES, DEFINITIONS, DEPENDENCIES, COPTS, LINKOPTS
# and DATA.

include_guard(GLOBAL)

# Detect the current build platform as a single uppercase token.
# One of: WINDOWS, ANDROID, EMSCRIPTEN, MACOS, LINUX
function(_targets_get_current_platform OUT_VAR)
  if(WIN32)
    set(${OUT_VAR} "WINDOWS" PARENT_SCOPE)
  elseif(ANDROID)
    set(${OUT_VAR} "ANDROID" PARENT_SCOPE)
  elseif(EMSCRIPTEN)
    set(${OUT_VAR} "EMSCRIPTEN" PARENT_SCOPE)
  elseif(APPLE)
    set(${OUT_VAR} "MACOS" PARENT_SCOPE)
  else()
    set(${OUT_VAR} "LINUX" PARENT_SCOPE)
  endif()
endfunction()

# Known platform sentinel tokens recognized by _targets_parse_platforms[_for].
set(_TARGETS_PLATFORM_KEYWORDS WINDOWS LINUX MACOS ANDROID EMSCRIPTEN DEFAULT)

# Escape marker. A token equal to this keyword forces the token that follows it
# to be treated as a literal value (added to the active bucket) instead of a
# platform sentinel. This is the escape hatch for values that legitimately
# collide with a sentinel word, e.g. a preprocessor definition named WINDOWS:
#   DEFINITIONS PUBLIC LITERAL WINDOWS   # defines the macro WINDOWS
# The marker escapes itself too: `LITERAL LITERAL` emits a literal `LITERAL`.
set(_TARGETS_PLATFORM_ESCAPE LITERAL)

# Filter a token list by platform. Pure function -- takes the platform
# explicitly so it can be unit-tested for any target platform from any host.
#
# Token rules:
#   - Tokens appearing before any sentinel are unconditional (always kept).
#   - After a sentinel (WINDOWS, LINUX, MACOS, ANDROID, EMSCRIPTEN, DEFAULT),
#     tokens belong to that platform's bucket until the next sentinel.
#   - The escape marker (LITERAL) consumes the next token as a literal value
#     for the active bucket, so a value that collides with a sentinel word can
#     still be passed through. The marker is dropped from the output.
#   - The output is: unconditional tokens + the tokens from the PLATFORM
#     bucket if PLATFORM was listed, otherwise the DEFAULT bucket if one
#     was provided, otherwise nothing.
#   - OUT_VAR_OTHER receives the tokens of every bucket that was left out.
#
# Usage:
#   _targets_parse_platforms_for(OUT_VAR "WINDOWS" <tokens...>)
function(_targets_parse_platforms_for OUT_VAR PLATFORM)
  set(_unconditional "")
  set(_current_section "")
  set(_listed_platforms "")
  set(_escaped FALSE)

  foreach(_kw ${_TARGETS_PLATFORM_KEYWORDS})
    set(_section_${_kw} "")
  endforeach()

  foreach(_token IN LISTS ARGN)
    if(NOT _escaped AND "${_token}" STREQUAL "${_TARGETS_PLATFORM_ESCAPE}")
      # Consume the marker; the next token is forced to be a literal value.
      set(_escaped TRUE)
      continue()
    endif()

    list(FIND _TARGETS_PLATFORM_KEYWORDS "${_token}" _idx)
    if(NOT _escaped AND NOT _idx EQUAL -1)
      set(_current_section "${_token}")
      if(NOT "${_token}" IN_LIST _listed_platforms)
        list(APPEND _listed_platforms "${_token}")
      endif()
    else()
      if(_current_section STREQUAL "")
        list(APPEND _unconditional "${_token}")
      else()
        list(APPEND _section_${_current_section} "${_token}")
      endif()
    endif()
    set(_escaped FALSE)
  endforeach()

  if(_escaped)
    message(FATAL_ERROR
      "_targets_parse_platforms_for: escape marker '${_TARGETS_PLATFORM_ESCAPE}' "
      "must be followed by a value")
  endif()

  set(_result ${_unconditional})
  set(_chosen "")
  if("${PLATFORM}" IN_LIST _listed_platforms)
    set(_chosen "${PLATFORM}")
  elseif("DEFAULT" IN_LIST _listed_platforms)
    set(_chosen DEFAULT)
  endif()
  set(_other "")
  foreach(_kw IN LISTS _listed_platforms)
    if(_kw STREQUAL _chosen)
      list(APPEND _result ${_section_${_kw}})
    else()
      list(APPEND _other ${_section_${_kw}})
    endif()
  endforeach()

  set(${OUT_VAR} "${_result}" PARENT_SCOPE)
  set(${OUT_VAR}_OTHER "${_other}" PARENT_SCOPE)
endfunction()

# Filter a token list by the current build platform. Convenience wrapper
# around _targets_parse_platforms_for.
function(_targets_parse_platforms OUT_VAR)
  _targets_get_current_platform(_current)
  _targets_parse_platforms_for(_result "${_current}" ${ARGN})
  set(${OUT_VAR} "${_result}" PARENT_SCOPE)
  set(${OUT_VAR}_OTHER "${_result_OTHER}" PARENT_SCOPE)
endfunction()
