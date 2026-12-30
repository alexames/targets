# Configure-mode tests for targets_enable_compiler_cache().
#
# A single scenario is selected via -DSCENARIO=... and paired with the CTest properties in
# the enclosing harness. The project enables no languages, so no scenario needs a C++
# toolchain; the scenarios that must reach the generate step do so with nothing to compile.
#
# Most positive scenarios name ${CMAKE_COMMAND} as the cache PROGRAM: find_program() has to
# resolve the name, and cmake is the one executable that exists on every machine that can run
# this test. The rule asks a program for its version and treats cmake as an unknown one. The
# scenarios about versions write a script that reports one.

cmake_minimum_required(VERSION 3.20)
project(TestCompilerCache LANGUAGES NONE)
set(CMAKE_CXX_COMPILER_ID GNU)  # The settings depend on it.

list(APPEND CMAKE_MODULE_PATH "${CMAKE_CURRENT_LIST_DIR}/../../../cmake")
include(Targets)

# Assert that nothing was wired: the two launchers and the resolved-program variable are all
# still undefined. CONTEXT names the scenario in the diagnostic.
function(assert_no_launcher CONTEXT)
  foreach(variable
      CMAKE_C_COMPILER_LAUNCHER
      CMAKE_CXX_COMPILER_LAUNCHER
      TARGETS_COMPILER_CACHE)
    if(DEFINED ${variable})
      message(FATAL_ERROR
        "${CONTEXT}: ${variable} is set to '${${variable}}', expected it to be left unset")
    endif()
  endforeach()
endfunction()

# Assert that both launchers are exactly the arguments after CONTEXT, which names the scenario
# in the diagnostic. Fails outright unless the generator runs launchers, so a scenario using
# this must select Ninja or a Makefile generator.
function(assert_exact_launcher CONTEXT)
  if(NOT CMAKE_GENERATOR MATCHES "Makefiles|Ninja")
    message(FATAL_ERROR
      "${CONTEXT}: the '${CMAKE_GENERATOR}' generator does not run compiler launchers, so "
      "this scenario cannot assert that one was set")
  endif()
  foreach(variable CMAKE_C_COMPILER_LAUNCHER CMAKE_CXX_COMPILER_LAUNCHER)
    set(launcher "${${variable}}")
    set(cached "$CACHE{${variable}}")
    if(NOT launcher STREQUAL "${ARGN}" OR NOT cached STREQUAL "${ARGN}")
      message(FATAL_ERROR
        "${CONTEXT}: ${variable} is '${launcher}' and '${cached}' in the cache, "
        "expected '${ARGN}'")
    endif()
  endforeach()
endfunction()

# Assert that both launchers run PROGRAM, which reports no ccache version, with BASE_DIR as
# its base directory.
function(assert_launcher CONTEXT PROGRAM BASE_DIR)
  if(NOT "${TARGETS_COMPILER_CACHE}" STREQUAL "${PROGRAM}")
    message(FATAL_ERROR
      "${CONTEXT}: TARGETS_COMPILER_CACHE is '${TARGETS_COMPILER_CACHE}', expected "
      "'${PROGRAM}'")
  endif()
  assert_exact_launcher("${CONTEXT}" "${CMAKE_COMMAND}" -E env "CCACHE_BASEDIR=${BASE_DIR}"
    "CCACHE_NOHASHDIR=1" "${PROGRAM}")
endfunction()

# Report the launcher for C++ that a REPRODUCIBLE target has.
function(reproducible_launcher OUT)
  if(NOT TARGET probe)
    add_custom_target(probe)
  endif()
  set_target_properties(probe PROPERTIES CXX_COMPILER_LAUNCHER "${CMAKE_CXX_COMPILER_LAUNCHER}")
  _targets_separate_cache_entries(probe)
  get_target_property(launcher probe CXX_COMPILER_LAUNCHER)
  set(${OUT} "${launcher}" PARENT_SCOPE)
endfunction()

# Write a program NAME into the build tree that says TEXT about its version, and return its path.
function(write_program OUT NAME TEXT)
  set(path "${CMAKE_CURRENT_BINARY_DIR}/${NAME}")
  if(CMAKE_HOST_WIN32)
    string(APPEND path ".bat")
    file(WRITE "${path}" "@if not \"%1\" == \"--version\" exit /b 1\n@echo ${TEXT}\n")
  else()
    file(WRITE "${path}" "#!/bin/sh\n[ \"$1\" = --version ] && echo ${TEXT}\n")
    file(CHMOD "${path}" PERMISSIONS OWNER_READ OWNER_WRITE OWNER_EXECUTE)
  endif()
  set(${OUT} "${path}" PARENT_SCOPE)
endfunction()

function(write_ccache OUT DIR VERSION)
  write_program(path "${DIR}/ccache" "ccache version ${VERSION}")
  set(${OUT} "${path}" PARENT_SCOPE)
endfunction()

_targets_cache_base_dir(default_base_dir)

if(SCENARIO STREQUAL "required_missing")
  # REQUIRED must turn a missing cache binary into a hard configure failure.
  targets_enable_compiler_cache(PROGRAM targets_no_such_compiler_cache REQUIRED)
  message(FATAL_ERROR "required_missing: REQUIRED did not fail on a missing cache binary")

elseif(SCENARIO STREQUAL "optional_missing")
  # Without REQUIRED the same missing binary must warn, leave the build uncached, and
  # configure to the end.
  targets_enable_compiler_cache(PROGRAM targets_no_such_compiler_cache)
  assert_no_launcher("optional_missing")

elseif(SCENARIO STREQUAL "foreign_launcher_kept")
  # A launcher the project wired up for itself is not this rule's to remove. Declining to
  # enable caching clears what the rule left in an earlier configure, and nothing else.
  if(NOT DEFINED CMAKE_CXX_COMPILER_LAUNCHER)
    message(FATAL_ERROR
      "foreign_launcher_kept: the harness must supply a launcher for the rule to leave alone")
  endif()
  set(foreign "${CMAKE_CXX_COMPILER_LAUNCHER}")
  targets_enable_compiler_cache(PROGRAM targets_no_such_compiler_cache)
  if(NOT "${CMAKE_CXX_COMPILER_LAUNCHER}" STREQUAL "${foreign}")
    message(FATAL_ERROR
      "foreign_launcher_kept: CMAKE_CXX_COMPILER_LAUNCHER is now "
      "'${CMAKE_CXX_COMPILER_LAUNCHER}', expected '${foreign}'")
  endif()

elseif(SCENARIO STREQUAL "unknown_arg")
  # A misspelled keyword must be rejected rather than silently ignored, the same as in every
  # other rule.
  targets_enable_compiler_cache(PROGRAMS "${CMAKE_COMMAND}")
  message(FATAL_ERROR "unknown_arg: a misspelled keyword was accepted")

elseif(SCENARIO STREQUAL "launcher_set")
  targets_enable_compiler_cache(PROGRAM "${CMAKE_COMMAND}")
  assert_launcher("launcher_set" "${CMAKE_COMMAND}" "${default_base_dir}")

elseif(SCENARIO STREQUAL "base_dir")
  # An explicit BASE_DIR above the source tree, which is what a project embedded in a larger
  # checkout needs so the whole checkout is rewritten and not just this subdirectory.
  get_filename_component(outer_dir "${CMAKE_SOURCE_DIR}" PATH)
  targets_enable_compiler_cache(PROGRAM "${CMAKE_COMMAND}" BASE_DIR "${outer_dir}")
  assert_launcher("base_dir" "${CMAKE_COMMAND}" "${outer_dir}")
  # The same as a setting of the project, which can be a relative path
  write_ccache(program bin 4.14)
  set(_targets_compiler_cache_ccache_sccache "${program}" CACHE FILEPATH "" FORCE)
  targets_configure(COMPILER_CACHE AUTO CACHE_BASE_DIR ..)
  assert_exact_launcher("CACHE_BASE_DIR" "${program}" "base_dir=${outer_dir}" "hash_dir=false")
  # REPRODUCIBLE names files in the same way, also in a build tree without a cache.
  set(TARGETS_COMPILER_CACHE OFF CACHE STRING "" FORCE)
  foreach(pair "..=${outer_dir}" "=${default_base_dir}")
    string(REPLACE "=" ";" pair "${pair}")
    list(GET pair 0 chosen)
    list(GET pair 1 expected)
    unset("_targets_${CMAKE_BINARY_DIR}_CACHE_BASE_DIR")
    targets_enable_compiler_cache(BASE_DIR "${chosen}")
    _targets_cache_base_dir(known)
    if(NOT known STREQUAL expected)
      message(FATAL_ERROR "base_dir: ${known} for '${chosen}', expected ${expected}")
    endif()
  endforeach()
  unset(TARGETS_COMPILER_CACHE CACHE)

elseif(SCENARIO STREQUAL "base_dir_case_normalized")
  # The case trap documented on targets_enable_compiler_cache(): an upper-cased path opens
  # the same directory on Windows, so only ccache notices. The rule must hand it the on-disk
  # spelling whatever case it was given.
  if(NOT WIN32)
    message(FATAL_ERROR
      "base_dir_case_normalized: paths are case sensitive here, so an upper-cased BASE_DIR "
      "names a different directory and there is nothing to normalize")
  endif()
  string(TOUPPER "${CMAKE_SOURCE_DIR}" shouting_dir)
  if("${shouting_dir}" STREQUAL "${CMAKE_SOURCE_DIR}")
    message(FATAL_ERROR
      "base_dir_case_normalized: '${CMAKE_SOURCE_DIR}' has no lowercase letters to change, "
      "so this scenario cannot build a case-mismatched base directory")
  endif()
  targets_enable_compiler_cache(PROGRAM "${CMAKE_COMMAND}" BASE_DIR "${shouting_dir}")
  assert_launcher("base_dir_case_normalized" "${CMAKE_COMMAND}" "${CMAKE_SOURCE_DIR}")

elseif(SCENARIO STREQUAL "base_dir_outside")
  # Pointing BASE_DIR at a subdirectory instead of the checkout root leaves the sources
  # outside it, so ccache rewrites nothing. That costs hits rather than correctness, so the
  # rule warns and still wires the launcher.
  set(inner_dir "${CMAKE_SOURCE_DIR}/not_an_ancestor")
  targets_enable_compiler_cache(PROGRAM "${CMAKE_COMMAND}" BASE_DIR "${inner_dir}")
  assert_launcher("base_dir_outside" "${CMAKE_COMMAND}" "${inner_dir}")

elseif(SCENARIO STREQUAL "base_dir_sibling_prefix")
  # A directory whose name merely starts the same way as the source tree's is not an ancestor
  # of it, and a plain string-prefix test would call it one.
  string(REGEX REPLACE ".$" "" truncated_dir "${CMAKE_SOURCE_DIR}")
  targets_enable_compiler_cache(PROGRAM "${CMAKE_COMMAND}" BASE_DIR "${truncated_dir}")
  assert_launcher("base_dir_sibling_prefix" "${CMAKE_COMMAND}" "${truncated_dir}")

elseif(SCENARIO STREQUAL "sccache_message")
  # An empty file named sccache is enough: only its name reaches the rule, which matches on
  # the basename and never runs the binary. No real sccache installation is involved.
  set(fake_sccache "${CMAKE_CURRENT_BINARY_DIR}/fake_bin/sccache")
  file(WRITE "${fake_sccache}" "")
  file(CHMOD "${fake_sccache}" PERMISSIONS OWNER_READ OWNER_WRITE OWNER_EXECUTE)
  targets_enable_compiler_cache(PROGRAM "${fake_sccache}")
  assert_launcher("sccache_message" "${fake_sccache}" "${default_base_dir}")

elseif(SCENARIO STREQUAL "sccache")
  # Checkouts must not share entries, because SCCACHE_BASEDIRS changes string literals, too. With MSVC, the
  # direct mode misses some headers, and without it nothing else keeps checkouts apart. The options of
  # REPRODUCIBLE need no help.
  set(ENV{SCCACHE_C_CUSTOM_CACHE_BUSTER} "mine")
  foreach(compiler MSVC GNU Clang)
    set(CMAKE_CXX_COMPILER_ID ${compiler})
    set(direct "")
    if(compiler STREQUAL "MSVC")
      set(direct "SCCACHE_DIRECT=false" "SCCACHE_C_CUSTOM_CACHE_BUSTER=mine${CMAKE_SOURCE_DIR}")
    endif()
    set(MSVC ON)  # Clang is clang-cl then.
    set(needed 0.20)
    if(compiler STREQUAL "GNU")
      set(MSVC OFF)
      set(needed 0.11)
    endif()
    foreach(version 0.7.7 0.10.0 0.11.0 0.19.0 0.20.0 0.23.0 1.0)
      write_program(program "${compiler}/${version}/sccache" "sccache ${version}")
      targets_enable_compiler_cache(PROGRAM "${program}" BASE_DIR "${CMAKE_SOURCE_DIR}")
      if(version VERSION_LESS needed)  # It can miss edits of headers.
        assert_no_launcher("sccache ${version} with ${compiler}")
        continue()
      endif()
      assert_exact_launcher("sccache ${version} with ${compiler}" "${CMAKE_COMMAND}" -E env
        "CCACHE_BASEDIR=${CMAKE_SOURCE_DIR}" "CCACHE_NOHASHDIR=1" ${direct} "${program}")
      reproducible_launcher(launcher)
      if(NOT launcher STREQUAL CMAKE_CXX_COMPILER_LAUNCHER)
        message(FATAL_ERROR "REPRODUCIBLE, sccache ${version} with ${compiler}: ${launcher}")
      endif()
    endforeach()
  endforeach()

elseif(SCENARIO STREQUAL "search")
  # A build directory keeps the program that it has found when a later configure has another PATH. But a
  # ccache that has come since replaces sccache. After a refusal, the next configure searches again.
  set(CMAKE_FIND_USE_CMAKE_SYSTEM_PATH FALSE)  # Only PATH counts.
  get_cmake_property(entries CACHE_VARIABLES)  # The test can have run here before.
  list(FILTER entries INCLUDE REGEX "^_targets_compiler_cache_")
  foreach(entry IN LISTS entries)
    unset(${entry} CACHE)
  endforeach()
  function(search_on path)
    set(folders ${path})
    list(TRANSFORM folders PREPEND "${CMAKE_CURRENT_BINARY_DIR}/")
    cmake_path(CONVERT "${folders}" TO_NATIVE_PATH_LIST native)
    set(ENV{PATH} "${native}")
    targets_enable_compiler_cache(${ARGN})
    if(DEFINED CMAKE_CXX_COMPILER_LAUNCHER)
      cmake_path(RELATIVE_PATH TARGETS_COMPILER_CACHE BASE_DIRECTORY "${CMAKE_CURRENT_BINARY_DIR}")
    else()
      set(TARGETS_COMPILER_CACHE "")
    endif()
    set(found "${TARGETS_COMPILER_CACHE}" PARENT_SCOPE)
  endfunction()
  foreach(name one/sccache two/ccache)
    file(WRITE "${CMAKE_CURRENT_BINARY_DIR}/${name}" "")
    file(CHMOD "${CMAKE_CURRENT_BINARY_DIR}/${name}" PERMISSIONS OWNER_READ OWNER_WRITE OWNER_EXECUTE)
  endforeach()
  foreach(step "one one/sccache" "none one/sccache" "one;two two/ccache" "one two/ccache")
    string(REPLACE " " ";" step "${step}")
    list(POP_BACK step expected)
    search_on("${step}")
    if(NOT found STREQUAL expected)
      message(FATAL_ERROR "search: '${found}' with ${step} on PATH, expected ${expected}")
    endif()
  endforeach()
  # These versions do not understand the messages of this compiler, or are too old for it.
  set(CMAKE_CXX_COMPILER_ID MSVC)
  set(MSVC ON)
  set(CMAKE_CXX_CL_SHOWINCLUDES_PREFIX "Nota: inclusión del archivo:  ")
  foreach(texts "sccache 0.10.0;sccache 0.23.0" "ccache version 4.14.1;ccache version 4.14.4")
    list(GET texts 0 old)
    list(GET texts 1 new)
    string(REGEX REPLACE " .*" "" name "${old}")
    write_program(program "old/${name}" "${old}")
    write_program(program "new/${name}" "${new}")
    get_filename_component(name "${program}" NAME)
    search_on(old PROGRAM ${name})
    set(first "${found}")
    search_on("new;old" PROGRAM ${name})
    if(NOT "${first}:${found}" STREQUAL ":new/${name}")
      message(FATAL_ERROR "search: '${first}' and then '${found}', expected nothing and new/${name}")
    endif()
  endforeach()

elseif(SCENARIO STREQUAL "versions")
  # ccache takes settings as arguments from 4.8 on. With MSVC, 4.12.2 up to 4.14 mixes up the
  # headers of checkouts that share a base directory, so each build tree keeps to itself, and only the
  # depend mode finds every header up to 4.14.3. A REPRODUCIBLE target shares its entries with
  # checkouts of the same layout. The directories in its options must not count, and with MSVC ccache
  # does not know that.
  foreach(compiler MSVC GNU)
    set(CMAKE_CXX_COMPILER_ID ${compiler})
    set(MSVC OFF)
    set(ignored "")
    if(compiler STREQUAL "MSVC")
      set(MSVC ON)
      set(ignored "ignore_options=-pathmap:*")
    endif()
    foreach(version 3.7.12 4.7.5 4.8 4.9.1 4.12.1 4.12.2 4.13.6 4.14 4.14.3 4.14.4 5.0)
      write_ccache(program "${compiler}/${version}" ${version})
      targets_enable_compiler_cache(PROGRAM "${program}" BASE_DIR "${CMAKE_SOURCE_DIR}")
      set(depend "")
      if(MSVC AND version VERSION_LESS 4.14.4)
        set(depend "depend_mode=true")
      endif()
      if(version VERSION_LESS 4.8)
        string(REPLACE "ignore_options" "CCACHE_IGNOREOPTIONS" old_ignored "${ignored}")
        string(REPLACE "depend_mode=true" "CCACHE_DEPEND=1" depend "${depend}")
        set(expected "${CMAKE_COMMAND}" -E env "CCACHE_BASEDIR=${CMAKE_SOURCE_DIR}"
          "CCACHE_NOHASHDIR=1" ${depend})
        set(reproducible ${expected} ${old_ignored} "CCACHE_NAMESPACE=<layout>" "${program}")
        list(APPEND expected "${program}")
      elseif(MSVC AND version MATCHES "^4[.]1(2[.]2|3)")
        set(expected "${program}" "hash_dir=false" "namespace=${CMAKE_BINARY_DIR}" ${depend})
        set(reproducible ${expected} ${ignored})
      else()
        set(expected "${program}" "base_dir=${CMAKE_SOURCE_DIR}" "hash_dir=false" ${depend})
        set(reproducible ${expected} ${ignored} "namespace=<layout>")
      endif()
      assert_exact_launcher("ccache ${version} with ${compiler}" ${expected})
      reproducible_launcher(launcher)
      string(REGEX REPLACE "(NAMESPACE|namespace)=[0-9a-f]+(;|$)" "\\1=<layout>\\2" launcher
        "${launcher}")
      if(NOT launcher STREQUAL reproducible)
        message(FATAL_ERROR "REPRODUCIBLE, ccache ${version} with ${compiler}: ${launcher}, "
          "expected ${reproducible}")
      endif()
    endforeach()
  endforeach()

  # The depend mode has to know how the messages about headers begin.
  set(CMAKE_CXX_COMPILER_ID MSVC)
  set(CMAKE_CXX_CL_SHOWINCLUDES_PREFIX "Hinweis: Einlesen der Datei:  ")
  foreach(version 4.7.5 4.14.1)
    write_ccache(program "german/${version}" ${version})
    targets_enable_compiler_cache(PROGRAM "${program}")
    if(NOT CMAKE_CXX_COMPILER_LAUNCHER MATCHES
       "(DEPEND=1|depend_mode=true);(CCACHE_MSVC_DEP_PREFIX|msvc_dep_prefix)=Hinweis: Einlesen der Datei:(;|$)")
      message(FATAL_ERROR "ccache ${version} for German messages: ${CMAKE_CXX_COMPILER_LAUNCHER}")
    endif()
  endforeach()
  set(CMAKE_CXX_CL_SHOWINCLUDES_PREFIX "Nota: inclusión del archivo:  ")
  write_ccache(program "spanish/4.14.4" 4.14.4)
  targets_enable_compiler_cache(PROGRAM "${program}" BASE_DIR "${CMAKE_SOURCE_DIR}")
  assert_exact_launcher("ccache 4.14.4 for Spanish messages" "${program}"
    "base_dir=${CMAKE_SOURCE_DIR}" "hash_dir=false")
  write_ccache(program "spanish/4.14.1" 4.14.1)
  targets_enable_compiler_cache(PROGRAM "${program}")
  assert_no_launcher("ccache 4.14.1 for Spanish messages")

  # cl prints paths in the code page of the console, and ccache takes them for UTF-8. It stops when it
  # has to use one with other letters: for a base directory, and in the depend mode.
  set(CMAKE_CXX_CL_SHOWINCLUDES_PREFIX "Note: including file: ")
  function(beyond_ascii compiler place)
    set(CMAKE_CXX_COMPILER_ID ${compiler})
    set(${place} "C:/Users/José/engine")
    set(PROJECT_SOURCE_DIR "${CMAKE_SOURCE_DIR}")
    foreach(version 4.14.1 4.14.4)
      write_ccache(program "${compiler}/${version}" ${version})
      targets_enable_compiler_cache(PROGRAM "${program}" BASE_DIR "${CMAKE_SOURCE_DIR}")
      if(compiler STREQUAL "MSVC" AND version STREQUAL "4.14.1")
        assert_no_launcher("ccache ${version} with letters beyond ASCII in ${place}")
      elseif(compiler STREQUAL "MSVC")
        assert_exact_launcher("ccache ${version} with letters beyond ASCII in ${place}" "${program}"
          "hash_dir=false" "namespace=${CMAKE_BINARY_DIR}")
      else()
        assert_exact_launcher("ccache ${version} for ${compiler} with letters beyond ASCII"
          "${program}" "base_dir=${CMAKE_SOURCE_DIR}" "hash_dir=false")
      endif()
    endforeach()
    write_program(program "${compiler}/sccache" "sccache 0.23.0")
    targets_enable_compiler_cache(PROGRAM "${program}")
    list(GET CMAKE_CXX_COMPILER_LAUNCHER -1 last)
    if(NOT last STREQUAL program)
      message(FATAL_ERROR "sccache with letters beyond ASCII: ${CMAKE_CXX_COMPILER_LAUNCHER}")
    endif()
  endfunction()
  foreach(place CMAKE_SOURCE_DIR CMAKE_BINARY_DIR CMAKE_PREFIX_PATH)
    beyond_ascii(MSVC ${place})
  endforeach()
  set(MSVC OFF)
  beyond_ascii(GNU CMAKE_BINARY_DIR)

elseif(SCENARIO STREQUAL "precompiled")
  # Targets with precompiled headers do without a cache that gives old ones, or that the compiler refuses.
  if(DEFINED compiler)
    set(CMAKE_CXX_COMPILER_ID ${compiler})
    if(program STREQUAL "ccache")
      write_ccache(path bin 4.14.4)
    else()
      write_program(path sccache "sccache 0.23.0")
    endif()
    targets_enable_compiler_cache(PROGRAM "${path}")
    add_custom_target(probe)
    set_target_properties(probe PROPERTIES PRECOMPILE_HEADERS common.h
      CXX_COMPILER_LAUNCHER "in-front;${CMAKE_CXX_COMPILER_LAUNCHER}")
    function(check)
      get_target_property(launcher probe CXX_COMPILER_LAUNCHER)
      if(NOT launcher STREQUAL "in-front")
        message(STATUS "cached")
      endif()
    endfunction()
    cmake_language(DEFER CALL check)
  else()
    foreach(case "GNU OFF sccache direct" "Clang OFF sccache cached" "Clang ON sccache cached"
        "GNU OFF ccache cached" "Clang OFF ccache cached" "Clang ON ccache direct"
        "MSVC ON ccache cached")
      separate_arguments(words UNIX_COMMAND "${case}")
      list(GET words 0 1 2 3 words)
      list(POP_FRONT words compiler msvc program expected)
      execute_process(COMMAND "${CMAKE_COMMAND}" -G "${CMAKE_GENERATOR}"
        "-DCMAKE_MAKE_PROGRAM=${CMAKE_MAKE_PROGRAM}" -DSCENARIO=precompiled -Dcompiler=${compiler}
        -DMSVC=${msvc} -Dprogram=${program} -S "${CMAKE_CURRENT_LIST_DIR}" -B "${CMAKE_BINARY_DIR}/tree"
        RESULT_VARIABLE result OUTPUT_VARIABLE printed ERROR_VARIABLE printed)
      set(actual direct)
      if(printed MATCHES "-- cached")
        set(actual cached)
      endif()
      if(result OR NOT actual STREQUAL expected)
        message(FATAL_ERROR "precompiled, ${case}: ${actual}\n${printed}")
      endif()
    endforeach()
  endif()

elseif(SCENARIO STREQUAL "namespace")
  # A namespace of the user keeps objects apart, for example those of releases. ccache reads it from
  # the environment or a file, unless its command line has another.
  if(CMAKE_HOST_WIN32)
    set(program "${CMAKE_CURRENT_BINARY_DIR}/bin/ccache.bat")
    file(WRITE "${program}"
      "@if \"%1\" == \"--version\" (echo ccache version 4.14.4) else (echo %1 %2: release)\n")
  else()
    set(program "${CMAKE_CURRENT_BINARY_DIR}/bin/ccache")
    file(WRITE "${program}"
      "#!/bin/sh\nif [ $1 = --version ]; then echo ccache version 4.14.4; else echo \"$1 $2: release\"; fi\n")
    file(CHMOD "${program}" PERMISSIONS OWNER_READ OWNER_WRITE OWNER_EXECUTE)
  endif()
  targets_enable_compiler_cache(PROGRAM "${program}")
  assert_exact_launcher("namespace" "${program}" "base_dir=${default_base_dir}" "hash_dir=false")
  reproducible_launcher(launcher)
  if(NOT launcher MATCHES ";namespace=--get-config namespace: release/[0-9a-f]+$")
    message(FATAL_ERROR "namespace: REPRODUCIBLE has the launcher ${launcher}")
  endif()

elseif(SCENARIO STREQUAL "layouts")
  # Checkouts share the entries of REPRODUCIBLE targets if they have their build trees at the same
  # place. An object of a library that is built by itself names its files in another way than one of a
  # project around it.
  write_ccache(program bin 4.14.4)
  targets_enable_compiler_cache(PROGRAM "${program}")
  function(namespace_of out source binary)
    set(CMAKE_SOURCE_DIR "/work/${source}")
    set(CMAKE_BINARY_DIR "/work/${binary}")
    reproducible_launcher(launcher)
    if(NOT launcher MATCHES "namespace=([0-9a-f]+)")
      message(FATAL_ERROR "layouts: ${launcher}")
    endif()
    set(${out} "${CMAKE_MATCH_1}" PARENT_SCOPE)
  endfunction()
  namespace_of(one one one/build)
  namespace_of(two two two/out)
  namespace_of(beside two two-build)
  namespace_of(whole engine engine/build)
  namespace_of(part engine/libs/core engine/build-core)
  if(NOT one STREQUAL two OR NOT one STREQUAL whole)
    message(FATAL_ERROR "layouts: the build trees of ${one}, ${two} and ${whole} share nothing")
  endif()
  if(one STREQUAL beside OR whole STREQUAL part)
    message(FATAL_ERROR "layouts: different places share ${one} or ${whole}")
  endif()

elseif(SCENARIO STREQUAL "former")
  # A project that has given up its compiler cache gets rid of the launcher in the build tree. It
  # does not call the rule any more, so that happens when it loads the module.
  if(step STREQUAL "first")
    write_ccache(program bin 4.14)
    targets_enable_compiler_cache(PROGRAM "${program}")
  elseif(step STREQUAL "0.15")
    # What this version wrote
    set(TARGETS_COMPILER_CACHE "${CMAKE_COMMAND}" CACHE FILEPATH
      "Compiler cache wired in by targets_enable_compiler_cache()" FORCE)
    foreach(language C CXX)
      set(CMAKE_${language}_COMPILER_LAUNCHER "${CMAKE_COMMAND}" -E env
        "CCACHE_BASEDIR=${CMAKE_SOURCE_DIR}" "CCACHE_NOHASHDIR=1" "${CMAKE_COMMAND}" CACHE STRING
        "Compiler launcher set by targets_enable_compiler_cache()" FORCE)
    endforeach()
  elseif(step STREQUAL "second")
    assert_no_launcher("former")
  else()
    foreach(step first second 0.15 second)
      execute_process(COMMAND "${CMAKE_COMMAND}" -G "${CMAKE_GENERATOR}"
        "-DCMAKE_MAKE_PROGRAM=${CMAKE_MAKE_PROGRAM}" -DSCENARIO=former -Dstep=${step}
        -S "${CMAKE_CURRENT_LIST_DIR}" -B "${CMAKE_BINARY_DIR}/tree"
        RESULT_VARIABLE result OUTPUT_VARIABLE printed ERROR_VARIABLE printed)
      if(result OR (step STREQUAL "first" AND NOT printed MATCHES "hash_dir="))
        message(FATAL_ERROR "former, ${step} step: ${printed}")
      endif()
    endforeach()
  endif()

elseif(SCENARIO STREQUAL "modes")
  # A later configure of the same build tree starts with the cache entries of the previous
  # one and none of its variables.
  macro(configure_again)
    foreach(variable TARGETS_COMPILER_CACHE CMAKE_C_COMPILER_LAUNCHER CMAKE_CXX_COMPILER_LAUNCHER
        _targets_cache_program)
      unset(${variable})
    endforeach()
    targets_configure(${ARGN})
  endmacro()

  # This scenario leaves cache entries behind, which a second run must not start with.
  foreach(variable TARGETS_COMPILER_CACHE CMAKE_C_COMPILER_LAUNCHER CMAKE_CXX_COMPILER_LAUNCHER
      _targets_compiler_cache_ccache_sccache _targets_cache_program)
    unset(${variable} CACHE)
  endforeach()
  # find_program() takes no script for a program on Windows, so these are empty files.
  foreach(dir old new)
    set(${dir} "${CMAKE_CURRENT_BINARY_DIR}/${dir}/ccache")
    if(CMAKE_HOST_WIN32)
      string(APPEND ${dir} ".exe")
    endif()
    file(WRITE "${${dir}}" "")
    file(CHMOD "${${dir}}" PERMISSIONS OWNER_READ OWNER_WRITE OWNER_EXECUTE)
  endforeach()
  set(ENV{PATH} "${CMAKE_CURRENT_BINARY_DIR}/old")
  configure_again(COMPILER_CACHE AUTO)
  assert_launcher("AUTO" "${old}" "${default_base_dir}")

  # An upgrade in another directory: the remembered program is gone.
  file(REMOVE "${old}")
  set(ENV{PATH} "${CMAKE_CURRENT_BINARY_DIR}/new")
  foreach(mode REQUIRED AUTO)
    configure_again(COMPILER_CACHE ${mode})
    assert_launcher("${mode} after a move" "${new}" "${default_base_dir}")
  endforeach()

  configure_again(COMPILER_CACHE OFF)
  assert_no_launcher("OFF after AUTO")
  targets_configure(COMPILER_CACHE AUTO)
  targets_configure(COMPILER_CACHE OFF)
  assert_no_launcher("OFF after AUTO in one configure")

  # The command line decides for a build tree, whatever the project asks for, and stays there.
  foreach(mode no AUTO off REQUIRED)
    set(TARGETS_COMPILER_CACHE "${mode}" CACHE STRING "" FORCE)
    foreach(arguments "COMPILER_CACHE;AUTO" "COMPILER_CACHE;OFF" "IDE_FOLDERS;ON")
      configure_again(${arguments})
      if(mode MATCHES "^(no|off)$")
        foreach(variable TARGETS_COMPILER_CACHE CMAKE_C_COMPILER_LAUNCHER CMAKE_CXX_COMPILER_LAUNCHER)
          if(${variable})
            message(FATAL_ERROR "${mode} for ${arguments}: ${variable} is '${${variable}}'")
          endif()
        endforeach()
      else()
        assert_launcher("${mode} for ${arguments}" "${new}" "${default_base_dir}")
      endif()
      if(NOT "$CACHE{TARGETS_COMPILER_CACHE}" STREQUAL mode)
        message(FATAL_ERROR "${mode} for ${arguments} became '$CACHE{TARGETS_COMPILER_CACHE}'")
      endif()
    endforeach()
  endforeach()
  unset(TARGETS_COMPILER_CACHE CACHE)
  configure_again(COMPILER_CACHE OFF)
  assert_no_launcher("OFF after REQUIRED")

  # Each language has a launcher of its own.
  foreach(mode AUTO OFF)
    set(CMAKE_C_COMPILER_LAUNCHER distcc CACHE STRING "" FORCE)
    configure_again(COMPILER_CACHE ${mode})
    set(cached "${CMAKE_CXX_COMPILER_LAUNCHER}")
    if(NOT CMAKE_C_COMPILER_LAUNCHER STREQUAL "distcc" OR (mode STREQUAL "OFF" AND cached)
       OR (mode STREQUAL "AUTO" AND NOT new IN_LIST cached))
      message(FATAL_ERROR
        "${mode} with a launcher for C: ${CMAKE_C_COMPILER_LAUNCHER}, and '${cached}' for C++")
    endif()
  endforeach()
  unset(CMAKE_C_COMPILER_LAUNCHER)
  unset(CMAKE_C_COMPILER_LAUNCHER CACHE)

  # A changed setting reaches a launcher that an earlier configure installed, also one of 0.15,
  # which had the program in the cache under this name.
  set(TARGETS_COMPILER_CACHE "${new}" CACHE FILEPATH
    "Compiler cache wired in by targets_enable_compiler_cache()" FORCE)
  foreach(language C CXX)
    set(CMAKE_${language}_COMPILER_LAUNCHER "${CMAKE_COMMAND}" -E env "CCACHE_BASEDIR=/elsewhere"
      "CCACHE_NOHASHDIR=1" "${new}" CACHE STRING "")
  endforeach()
  configure_again(COMPILER_CACHE AUTO)
  assert_launcher("AUTO with another base directory" "${new}" "${default_base_dir}")

  # The launcher of a user survives every mode, even one that runs the same program.
  foreach(launcher "distcc" "${new}")
    foreach(language C CXX)
      set(CMAKE_${language}_COMPILER_LAUNCHER "${launcher}" CACHE STRING "" FORCE)
    endforeach()
    foreach(mode AUTO REQUIRED OFF)
      configure_again(COMPILER_CACHE ${mode})
      assert_exact_launcher("${mode} with a user's launcher" "${launcher}")
    endforeach()
  endforeach()

elseif(SCENARIO STREQUAL "embedded")
  # An embedded project decides for itself only, in this configure and in later ones.
  write_ccache(program bin 4.14)
  set(_targets_compiler_cache_ccache_sccache "${program}" CACHE FILEPATH "" FORCE)
  foreach(outer OFF AUTO)
    foreach(embedded_mode OFF AUTO)
      targets_configure(COMPILER_CACHE ${outer})
      set(before "${CMAKE_CXX_COMPILER_LAUNCHER}|$CACHE{CMAKE_CXX_COMPILER_LAUNCHER}")
      add_subdirectory(embedded "embedded_${outer}_${embedded_mode}")
      set(after "${CMAKE_CXX_COMPILER_LAUNCHER}|$CACHE{CMAKE_CXX_COMPILER_LAUNCHER}")
      if(NOT before STREQUAL after)
        message(FATAL_ERROR "embedded: ${embedded_mode} in it turned '${before}' to '${after}'")
      endif()
      foreach(pair "${outer}=${before}" "${embedded_mode}=${embedded_launcher}")
        if(NOT pair MATCHES "^(OFF=[|]?$|AUTO=.*base_dir)")
          message(FATAL_ERROR "embedded: unexpected launcher ${pair}")
        endif()
      endforeach()
    endforeach()
  endforeach()

elseif(SCENARIO STREQUAL "default_base_dir")
  # Each entry is a source tree, a build tree and the directory that covers both.
  set(cases
    "/work/a|/work/a/build|/work/a"
    "/work/a/source|/work/a/build|/work/a"
    "/work/a|/work/a-build|/work"
    "/work/a|/builds/a|/work/a")
  if(CMAKE_HOST_WIN32)
    list(APPEND cases "C:/work/a|C:/work/b/build|C:/work" "C:/a|C:/b|C:/a" "C:/work/a|D:/work/a|C:/work/a")
  endif()
  foreach(case IN LISTS cases)
    string(REPLACE "|" ";" case "${case}")
    list(GET case 0 CMAKE_SOURCE_DIR)
    list(GET case 1 CMAKE_BINARY_DIR)
    list(GET case 2 expected)
    _targets_cache_base_dir(actual)
    if(NOT actual STREQUAL expected)
      message(FATAL_ERROR "default_base_dir: '${actual}' for ${case}")
    endif()
  endforeach()

elseif(SCENARIO STREQUAL "no_compiler")
  # On Windows, ccache can need other settings for MSVC, and nobody knows yet whether that is it.
  unset(CMAKE_CXX_COMPILER_ID)
  write_ccache(program bin 4.14.1)
  targets_enable_compiler_cache(PROGRAM "${program}")
  if(CMAKE_HOST_WIN32)
    assert_no_launcher("no_compiler")
  else()
    assert_exact_launcher("no_compiler" "${program}" "base_dir=${default_base_dir}" "hash_dir=false")
  endif()

elseif(SCENARIO STREQUAL "generator_guard")
  if(CMAKE_GENERATOR MATCHES "Makefiles|Ninja")
    message(FATAL_ERROR
      "generator_guard: the '${CMAKE_GENERATOR}' generator runs compiler launchers, so this "
      "scenario would pass against unguarded code")
  endif()
  targets_enable_compiler_cache(PROGRAM "${CMAKE_COMMAND}")
  assert_no_launcher("generator_guard")

else()
  message(FATAL_ERROR "test harness: unknown or unset SCENARIO '${SCENARIO}'")
endif()
