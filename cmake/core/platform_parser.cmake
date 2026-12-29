# Helpers for filtering argument lists by build platform. The rules apply them to every list of
# files, folders, options, definitions, packages and targets. Lists that can hold any words, such
# as LABELS or the arguments of a program, stay as they are.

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

# Filter a token list by platform. Pure function -- takes the platform
# explicitly so it can be unit-tested for any target platform from any host.
#
# Token rules:
#   - Tokens appearing before any sentinel are unconditional (always kept).
#   - After a sentinel (WINDOWS, LINUX, MACOS, ANDROID, EMSCRIPTEN, DEFAULT),
#     tokens belong to that platform's bucket until the next sentinel.
#   - The escape marker (LITERAL) consumes the next token as a literal value
#     for the active bucket, so a value that collides with a sentinel word can
#     still be passed through, e.g. a preprocessor definition named WINDOWS:
#       DEFINITIONS PUBLIC LITERAL WINDOWS
#     The marker is dropped from the output. It escapes itself, too.
#   - The output is: unconditional tokens + the tokens from the PLATFORM
#     bucket if PLATFORM was listed, otherwise the DEFAULT bucket if one
#     was provided, otherwise nothing.
#   - OUT_VAR_OTHER receives the tokens of every bucket that was left out.
#
# Usage:
#   _targets_parse_platforms_for(OUT_VAR "WINDOWS" <tokens...>)
function(_targets_parse_platforms_for OUT_VAR PLATFORM)
  # Not at the top of this file, where only the first directory that loads it would see them.
  set(_keywords WINDOWS LINUX MACOS ANDROID EMSCRIPTEN DEFAULT)
  set(_escape LITERAL)
  set(_unconditional "")
  set(_current_section "")
  set(_listed_platforms "")
  set(_escaped FALSE)

  foreach(_kw IN LISTS _keywords)
    set(_section_${_kw} "")
  endforeach()

  cmake_parse_arguments(PARSE_ARGV 2 _given "" "" "")  # ARGN would split a value at its semicolons.
  foreach(_token IN LISTS _given_UNPARSED_ARGUMENTS)
    string(REPLACE ";" "\\;" _token "${_token}")
    if(NOT _escaped AND "${_token}" STREQUAL "${_escape}")
      # Consume the marker; the next token is forced to be a literal value.
      set(_escaped TRUE)
      continue()
    endif()

    list(FIND _keywords "${_token}" _idx)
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
      "_targets_parse_platforms_for: escape marker '${_escape}' "
      "must be followed by a value")
  endif()

  set(_result "${_unconditional}")
  set(_chosen "")
  if("${PLATFORM}" IN_LIST _listed_platforms)
    set(_chosen "${PLATFORM}")
  elseif("DEFAULT" IN_LIST _listed_platforms)
    set(_chosen DEFAULT)
  endif()
  set(_other "")
  foreach(_kw IN LISTS _listed_platforms)
    if(_section_${_kw} STREQUAL "")
      continue()
    elseif(_kw STREQUAL _chosen)
      list(APPEND _result "${_section_${_kw}}")
    else()
      list(APPEND _other "${_section_${_kw}}")
    endif()
  endforeach()

  set(${OUT_VAR} "${_result}" PARENT_SCOPE)
  set(${OUT_VAR}_OTHER "${_other}" PARENT_SCOPE)
endfunction()

# Filter the lists <PREFIX>_<KEYWORD> of the calling function for each KEYWORD in ARGN. A list
# without any of the platform words is left alone. The copies of inputs that an interrupted build
# leaves behind are no files of the project, but file(GLOB_RECURSE) can find them.
macro(_targets_pick_platforms PREFIX)
  foreach(_targets_key ${ARGN})
    if("${${PREFIX}_${_targets_key}}" MATCHES "(^|[/;])_targets/run/")
      list(FILTER ${PREFIX}_${_targets_key} EXCLUDE REGEX "(^|/)_targets/run/")
    endif()
    if("${${PREFIX}_${_targets_key}}" MATCHES
       "(^|;)(WINDOWS|LINUX|MACOS|ANDROID|EMSCRIPTEN|DEFAULT|LITERAL)(;|$)")
      _targets_parse_platforms(${PREFIX}_${_targets_key} ${${PREFIX}_${_targets_key}})
    endif()
  endforeach()
endmacro()

# Filter a token list by the current build platform. Convenience wrapper
# around _targets_parse_platforms_for.
function(_targets_parse_platforms OUT_VAR)
  cmake_parse_arguments(PARSE_ARGV 1 _given "" "" "")
  set(_result "${_given_UNPARSED_ARGUMENTS}")
  set(_result_OTHER "")
  # Most lists have none of the words, and each rule has many lists.
  if("${_result}" MATCHES "(^|;)(WINDOWS|LINUX|MACOS|ANDROID|EMSCRIPTEN|DEFAULT|LITERAL)(;|$)")
    _targets_get_current_platform(_current)
    _targets_parse_platforms_for(_result "${_current}" ${_given_UNPARSED_ARGUMENTS})
  endif()
  set(${OUT_VAR} "${_result}" PARENT_SCOPE)
  set(${OUT_VAR}_OTHER "${_result_OTHER}" PARENT_SCOPE)
endfunction()
