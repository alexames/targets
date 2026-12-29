include_guard(GLOBAL)
include("${CMAKE_CURRENT_LIST_DIR}/output_paths.cmake")
include("${CMAKE_CURRENT_LIST_DIR}/package_config.cmake")
include("${CMAKE_CURRENT_LIST_DIR}/properties.cmake")
include("${CMAKE_CURRENT_LIST_DIR}/../utils/compiler_cache.cmake")

# An empty value turns a setting off. Without this, CMake would drop it with a warning.
if(POLICY CMP0174)
  cmake_policy(SET CMP0174 NEW)
endif()

# Stop when a rule got an argument that it does not know or a keyword without its value. ARGN has
# the keywords whose lists can be empty, because a variable in the list can be.
function(_targets_check rule prefix)
  if(NOT "${${prefix}_UNPARSED_ARGUMENTS}" STREQUAL "")
    string(REPLACE ";" ", " arguments "${${prefix}_UNPARSED_ARGUMENTS}")
    message(FATAL_ERROR
      "${rule}: unexpected arguments: ${arguments}. This is usually a misspelled keyword, or a "
      "second value for a keyword that takes one.")
  endif()
  set(keywords "${${prefix}_KEYWORDS_MISSING_VALUES}")
  if(keywords AND ARGN)
    list(REMOVE_ITEM keywords ${ARGN})
  endif()
  if(keywords)
    string(REPLACE ";" ", " keywords "${keywords}")
    message(FATAL_ERROR "${rule}: missing values for ${keywords}.")
  endif()
  _targets_check_spelling("${rule}" ${prefix} "${ARGN}" ${ARGN})
endfunction()

# Report keywords without the parts that are easily mistaken: underscores and the plural.
function(_targets_plain_words out words)
  string(REPLACE "_" "" words "${words}")
  string(REGEX REPLACE "IES(;|$)" "Y\\1" words "${words}")
  string(REGEX REPLACE "S(;|$)" "\\1" words "${words}")
  set(${out} "${words}" PARENT_SCOPE)
endfunction()

# Stop at an entry of a list that is almost a keyword. CMake takes a misspelled keyword for one
# more entry of the list before it. ARGN has the keywords of the lists. In some of them, any word
# can be right. A macro can have such a name, so that is only a warning. So can a target, a file or a
# folder. Stop at a LITERAL without a word behind it, too.
function(_targets_check_spelling rule prefix keywords)
  set(plain "")
  foreach(key IN LISTS ARGN)
    if("${${prefix}_${key}}" MATCHES "(^|;)LITERAL$" AND NOT "${${prefix}_${key}}" MATCHES "LITERAL;LITERAL$"
       AND NOT key MATCHES "^(PROPERTIES|ARGUMENTS|ARGS|COMMAND|LABELS)$")
      message(FATAL_ERROR
        "${rule}: LITERAL is the last word of the list ${key}. It marks the word after it as a plain "
        "one that is no platform. For the word LITERAL itself, write LITERAL LITERAL.")
    endif()
    if(NOT "${${prefix}_${key}}" MATCHES "(^|;)[A-Z][A-Z_]+(;|$)"
       OR key MATCHES "^(PROPERTIES|ARGUMENTS|ARGS|COMMAND|LABELS|ENVIRONMENT)$")
      continue()
    endif()
    set(previous "")
    foreach(word IN LISTS ${prefix}_${key})
      set(index -1)
      if(word MATCHES "^[A-Z][A-Z_]+$" AND NOT word MATCHES "^(PUBLIC|PRIVATE)$")
        if(plain STREQUAL "")
          _targets_plain_words(plain "${keywords}")
        endif()
        _targets_plain_words(short "${word}")
        list(FIND plain "${short}" index)
      endif()
      if(NOT index EQUAL -1 AND NOT previous STREQUAL "LITERAL")
        # Unlike if(EXISTS), this tells INCLUDE from include on every system.
        _targets_glob_path(folder "${CMAKE_CURRENT_SOURCE_DIR}")
        file(GLOB names RELATIVE "${CMAKE_CURRENT_SOURCE_DIR}" "${folder}/*")
        if(TARGET "${word}" OR "${word}" IN_LIST names)
          set(previous "${word}")
          continue()
        endif()
        list(GET keywords ${index} keyword)
        set(level FATAL_ERROR)
        if(key STREQUAL "DEFINITIONS")
          set(level WARNING)
        endif()
        set(advice " If not, write LITERAL ${word}.")
        if(key MATCHES "^(RESOURCE_LOCK|FIXTURES_[A-Z]+)$")
          set(advice "")  # These know no LITERAL.
        endif()
        message(${level}
          "${rule}: the list ${key} has the entry ${word}, which is probably meant as the keyword "
          "${keyword}.${advice}")
      endif()
      set(previous "${word}")
    endforeach()
  endforeach()
endfunction()

# Stop a rule that comes before project(), or whose target has the name of another one. The calling
# rule has set context.
function(_targets_check_new_target name)
  if("${PROJECT_NAME}" STREQUAL "")
    message(FATAL_ERROR "${context} comes before project(). Call that first.")
  elseif(TARGET "${name}")
    _targets_property(place TARGET "${name}" PROPERTY SOURCE_DIR)
    message(FATAL_ERROR
      "${context}: there is a target of that name already, in ${place}. In one build, each name can "
      "stand for one target only.")
  endif()
endfunction()

# Report whether the enclosing project is the one that CMake was started for, and not one that
# another project embeds. What runs before the first project() belongs to it too.
function(_targets_is_top_level out)
  set(${out} FALSE PARENT_SCOPE)
  if("${PROJECT_SOURCE_DIR}" STREQUAL "" OR PROJECT_SOURCE_DIR STREQUAL CMAKE_SOURCE_DIR)
    set(${out} TRUE PARENT_SCOPE)
  endif()
endfunction()

# Report whether the value of a setting that can also be a path or a mode turns it off.
function(_targets_is_off out value)
  string(TOUPPER "${value}" value)
  set(${out} FALSE PARENT_SCOPE)
  if(value MATCHES "^(OFF|FALSE|NO|0)$")
    set(${out} TRUE PARENT_SCOPE)
  endif()
endfunction()

# Report whether it only turns the setting on, which leaves the rest to the default.
function(_targets_is_on out value)
  string(TOUPPER "${value}" value)
  set(${out} FALSE PARENT_SCOPE)
  if(value MATCHES "^(ON|TRUE|YES|1|AUTO)$")
    set(${out} TRUE PARENT_SCOPE)
  endif()
endfunction()

# Report what the enclosing project uses for a setting of targets_configure(). -DTARGETS_<key> on
# the command line wins over the call. ARGN is the default.
#
# The project can have a variable of that name for something else, so only the cache counts. Some
# settings were variables up to 0.15, two of them with another name, and still are, where the project
# does not call targets_configure() for them. An empty entry of the cache is what a cleared field of
# cmake-gui leaves.
#
# Variables reach subdirectories, and so projects that are embedded there. The settings of a
# call carry the build directory of its project to keep them apart.
function(_targets_setting out key)
  set(former "")
  if(key STREQUAL "EDIT_AND_CONTINUE")
    set(former TARGETS_MSVC_EDIT_AND_CONTINUE)
  elseif(key STREQUAL "TEST_FRAMEWORK")
    set(former TARGETS_TESTING_FRAMEWORK)
  elseif(key MATCHES "^(STAGE_RUNTIME_DLLS|SCAN_FOR_MODULES)$")
    set(former "TARGETS_${key}")
  endif()
  set(value "${TARGETS_${key}}")  # Otherwise, CMake would report the option as unused.
  set(value "${ARGN}")
  if(NOT "$CACHE{TARGETS_${key}}" STREQUAL "")
    set(value "$CACHE{TARGETS_${key}}")
    set(switches WERROR LTO POSITION_INDEPENDENT_CODE SCAN_FOR_MODULES EDIT_AND_CONTINUE
      STAGE_RUNTIME_DLLS REPRODUCIBLE INCLUDE_CHECKS)
    string(TOUPPER "${value}" word)
    if(key IN_LIST switches AND NOT word MATCHES "^(ON|TRUE|YES|Y|1|OFF|FALSE|NO|N|0)$")
      message(FATAL_ERROR "TARGETS_${key} is '${value}' in the cache. Use ON or OFF.")
    endif()
  elseif(former AND NOT "$CACHE{${former}}" STREQUAL "")
    set(value "$CACHE{${former}}")
  elseif(DEFINED "_targets_${PROJECT_BINARY_DIR}_${key}")
    set(value "${_targets_${PROJECT_BINARY_DIR}_${key}}")
  elseif(former AND NOT "${${former}}" STREQUAL "")
    set(value "${${former}}")
  elseif(DEFINED TARGETS_DEFAULT_${key})
    set(value "${TARGETS_DEFAULT_${key}}")
  endif()
  set(${out} "${value}" PARENT_SCOPE)
endfunction()

# Up to 0.15, option() wrote these defaults into the cache of a build tree, where they would now
# pass for a choice of the user and win over targets_configure().
function(_targets_forget_former_defaults)
  foreach(entry "TARGETS_MSVC_EDIT_AND_CONTINUE;ON;^Inject MSVC /ZI"
      "TARGETS_STAGE_RUNTIME_DLLS;ON;^Copy dependency runtime DLLs"
      "TARGETS_SCAN_FOR_MODULES;OFF;^Leave module-import scanning")
    list(POP_FRONT entry variable default help)
    # Read it on every system, or CMake reports an option as unused that only some of them need.
    string(REPLACE "MSVC_" "" key "${variable}")
    set(value "${${variable}}${${key}}")
    if(DEFINED CACHE{${variable}} AND "$CACHE{${variable}}" STREQUAL default)
      _targets_property(description CACHE ${variable} PROPERTY HELPSTRING)
      if(description MATCHES "${help}")
        unset(${variable} CACHE)
      endif()
    endif()
  endforeach()
endfunction()
_targets_forget_former_defaults()

# Turn on the folders of targets, which the IDE generators ignore otherwise. This counts for the
# whole build, so a project that is embedded in another one leaves the choice to the parent.
function(_targets_use_ide_folders)
  _targets_is_top_level(top)
  _targets_property(done GLOBAL PROPERTY _targets_ide_folders)
  if(top AND NOT done)
    set_property(GLOBAL PROPERTY _targets_ide_folders TRUE)
    set_property(GLOBAL PROPERTY USE_FOLDERS ON)
  endif()
endfunction()

# Warn at the end of a directory if the settings of a targets_configure() call did not reach it.
# They are variables, which are gone when a function around the call returns.
function(_targets_check_settings variable)
  if(NOT DEFINED "${variable}")
    message(WARNING
      "targets_configure: this directory does not have the settings of the call, because that is "
      "inside of a function. Move it to the CMakeLists.txt, or make the function a macro.")
  endif()
endfunction()

# Report the packages that the calling directory has found so far. PACKAGES_FOUND has those of others, too.
function(_targets_packages_here out)
  _targets_property(names GLOBAL PROPERTY PACKAGES_FOUND)
  set(result "")
  foreach(name IN LISTS names)
    string(TOUPPER "${name}" upper)  # Some Find modules set only the variable with this name.
    if("${${name}_FOUND}" OR ("${${upper}_FOUND}" AND NOT upper IN_LIST names))
      list(APPEND result "${name}")
    endif()
  endforeach()
  set(${out} "${result}" PARENT_SCOPE)
endfunction()

# Set the defaults of the enclosing project: once, after project() and before its first rule.
# docs/API.md describes the settings.
function(targets_configure)
  set(switches TESTING IDE_FOLDERS COMPILE_COMMANDS WERROR LTO POSITION_INDEPENDENT_CODE
    SCAN_FOR_MODULES EDIT_AND_CONTINUE STAGE_RUNTIME_DLLS REPRODUCIBLE INCLUDE_CHECKS)
  set(values SOURCE_ROOT BINARY_ROOT HEADER_DIR CXX_STANDARD WARNINGS TEST_FRAMEWORK
    TEST_DISCOVERY COMPILER_CACHE CACHE_BASE_DIR CODEGEN_CACHE)
  set(lists SANITIZERS DEFINITIONS COPTS LINKOPTS DEPENDENCIES)
  cmake_parse_arguments(PARSE_ARGV 0 cfg "" "${switches};${values}" "${lists}")

  # A switch without a value is on. Up to CMake 3.30, an empty value leaves its variable unset.
  foreach(key IN LISTS switches)
    string(TOUPPER "${cfg_${key}}" value)
    if(key IN_LIST cfg_KEYWORDS_MISSING_VALUES)
      list(REMOVE_ITEM cfg_KEYWORDS_MISSING_VALUES ${key})
      set(cfg_${key} ON)
    elseif(value MATCHES "^(ON|TRUE|YES|1)$")
      set(cfg_${key} ON)
    elseif(value MATCHES "^(OFF|FALSE|NO|0)$" OR (value STREQUAL "" AND key IN_LIST ARGV))
      set(cfg_${key} OFF)
    elseif(NOT value STREQUAL "")
      message(FATAL_ERROR "targets_configure: ${key} is '${cfg_${key}}'. Use ON or OFF.")
    endif()
  endforeach()
  # An empty value for one of these asks for the default.
  foreach(key IN LISTS values)
    if("${cfg_${key}}" STREQUAL "")
      unset(cfg_${key})
    endif()
  endforeach()
  foreach(key COMPILER_CACHE CODEGEN_CACHE)
    _targets_is_off(disabled "${cfg_${key}}")
    if(disabled)
      set(cfg_${key} OFF)
    endif()
  endforeach()
  _targets_check(targets_configure cfg ${lists})
  _targets_check_spelling(targets_configure cfg "${switches};${values}" ${lists})

  if(NOT PROJECT_BINARY_DIR)
    message(FATAL_ERROR "targets_configure: call project() first, because the settings belong to one.")
  endif()
  _targets_property(declared GLOBAL PROPERTY "_targets_${PROJECT_BINARY_DIR}")
  if(declared)
    list(GET declared 0 declared)
    message(WARNING
      "targets_configure: '${declared}' is declared already and does not get these settings. "
      "Call this before the first rule of ${PROJECT_NAME}.")
  endif()

  foreach(allowed "TEST_FRAMEWORK;gtest;catch2;doctest;none" "TEST_DISCOVERY;PRE_TEST;POST_BUILD"
      "COMPILER_CACHE;AUTO;REQUIRED;OFF")
    list(POP_FRONT allowed key)
    if(DEFINED cfg_${key} AND NOT cfg_${key} IN_LIST allowed)
      string(REPLACE ";" ", " allowed "${allowed}")
      message(FATAL_ERROR "targets_configure: ${key} is '${cfg_${key}}'. Use one of: ${allowed}.")
    endif()
  endforeach()
  _targets_validate_warnings(targets_configure "${cfg_WARNINGS}")

  _targets_is_on(chosen "${cfg_CODEGEN_CACHE}")
  if(cfg_CODEGEN_CACHE AND NOT chosen AND NOT cfg_CODEGEN_CACHE STREQUAL "OFF")
    get_filename_component(cfg_CODEGEN_CACHE "${cfg_CODEGEN_CACHE}" ABSOLUTE
      BASE_DIR "${CMAKE_BINARY_DIR}")
  endif()
  foreach(key SOURCE BINARY)
    if(cfg_${key}_ROOT)
      get_filename_component(cfg_${key}_ROOT "${cfg_${key}_ROOT}" ABSOLUTE
        BASE_DIR "${CMAKE_CURRENT_${key}_DIR}")
    endif()
  endforeach()
  if(cfg_CACHE_BASE_DIR)
    get_filename_component(cfg_CACHE_BASE_DIR "${cfg_CACHE_BASE_DIR}" ABSOLUTE)
  endif()
  if(cfg_BINARY_ROOT)
    _targets_build_path(cfg_BINARY_ROOT "${cfg_BINARY_ROOT}" "targets_configure BINARY_ROOT")
  endif()
  foreach(key IN LISTS lists)
    if(DEFINED cfg_${key})
      _targets_parse_platforms(cfg_${key} ${cfg_${key}})
    endif()
  endforeach()
  foreach(key SOURCE_ROOT BINARY_ROOT HEADER_DIR CXX_STANDARD WARNINGS WERROR SANITIZERS LTO
      POSITION_INDEPENDENT_CODE DEFINITIONS COPTS LINKOPTS SCAN_FOR_MODULES EDIT_AND_CONTINUE
      STAGE_RUNTIME_DLLS REPRODUCIBLE INCLUDE_CHECKS TEST_FRAMEWORK CODEGEN_CACHE
      CACHE_BASE_DIR)
    if(DEFINED cfg_${key})
      set(name "_targets_${PROJECT_BINARY_DIR}_${key}")
      set("${name}" "${cfg_${key}}")
      set("${name}" "${cfg_${key}}" PARENT_SCOPE)
    endif()
  endforeach()

  set(name "_targets_${PROJECT_BINARY_DIR}_CONFIGURED")
  set("${name}" TRUE PARENT_SCOPE)
  cmake_language(EVAL CODE "cmake_language(DEFER CALL _targets_check_settings [==[${name}]==])")

  # The property counts for the whole build, so an embedded project leaves it to the parent.
  _targets_is_top_level(top)
  if(DEFINED cfg_IDE_FOLDERS AND top)
    set_property(GLOBAL PROPERTY USE_FOLDERS "${cfg_IDE_FOLDERS}")
  endif()
  if(DEFINED cfg_COMPILE_COMMANDS AND "${CMAKE_EXPORT_COMPILE_COMMANDS}" STREQUAL "")
    set(CMAKE_EXPORT_COMPILE_COMMANDS "${cfg_COMPILE_COMMANDS}" PARENT_SCOPE)
  endif()
  if(cfg_TESTING)
    if("${_targets_no_tests_of}" STREQUAL "${PROJECT_BINARY_DIR}")
      # An earlier call of this project turned them off.
      unset(BUILD_TESTING)
      unset(BUILD_TESTING PARENT_SCOPE)
      unset(_targets_no_tests_of PARENT_SCOPE)
    endif()
    option(BUILD_TESTING "Build tests" ON)
    if(BUILD_TESTING)
      enable_testing()
      # The command turns testing on with a variable, which has to reach the directory.
      set(CMAKE_TESTING_ENABLED ON PARENT_SCOPE)
    endif()
  elseif(DEFINED cfg_TESTING)
    # In the cache, this would count for the other projects of the build and for later calls.
    if(BUILD_TESTING OR NOT DEFINED BUILD_TESTING)
      set(_targets_no_tests_of "${PROJECT_BINARY_DIR}" PARENT_SCOPE)
    endif()
    set(BUILD_TESTING OFF PARENT_SCOPE)
  endif()
  # An embedded project does not see the settings of its parent, but it does see a variable of CMake.
  if(_targets_discovery_of AND NOT _targets_discovery_of STREQUAL PROJECT_BINARY_DIR)
    unset(CMAKE_GTEST_DISCOVER_TESTS_DISCOVERY_MODE)
    unset(CMAKE_GTEST_DISCOVER_TESTS_DISCOVERY_MODE PARENT_SCOPE)
    unset(_targets_discovery_of PARENT_SCOPE)
  endif()
  if(DEFINED cfg_TEST_DISCOVERY AND NOT DEFINED CMAKE_GTEST_DISCOVER_TESTS_DISCOVERY_MODE)
    set(CMAKE_GTEST_DISCOVER_TESTS_DISCOVERY_MODE "${cfg_TEST_DISCOVERY}" PARENT_SCOPE)
    set(_targets_discovery_of "${PROJECT_BINARY_DIR}" PARENT_SCOPE)
  endif()
  # The command line decides for the project that CMake runs for, and for others that use a cache.
  _targets_cache_choice(choice)
  if(NOT choice STREQUAL "" AND (top OR DEFINED cfg_COMPILER_CACHE))
    set(cfg_COMPILER_CACHE "${choice}")
  endif()
  if(cfg_COMPILER_CACHE STREQUAL "OFF")
    _targets_forget_compiler_cache()
    _targets_return_compiler_cache()
  elseif(DEFINED cfg_COMPILER_CACHE)
    set(arguments "")
    if(cfg_COMPILER_CACHE STREQUAL "REQUIRED")
      list(APPEND arguments REQUIRED)
    endif()
    if(cfg_CACHE_BASE_DIR)
      list(APPEND arguments BASE_DIR "${cfg_CACHE_BASE_DIR}")
    endif()
    targets_enable_compiler_cache(${arguments})
    _targets_return_compiler_cache()
  endif()

  if(cfg_DEPENDENCIES)
    # find_package() sets variables for its caller, such as <package>_VERSION, and may add to
    # CMAKE_MODULE_PATH. Hand on what it changed. CMake 4.4 warns about reading two of them.
    set(_targets_own "^(_targets_|CMAKE_MATCH_|CMAKE_(WARN|ERROR)_DEPRECATED$)")
    get_directory_property(_targets_names VARIABLES)
    list(FILTER _targets_names EXCLUDE REGEX "${_targets_own}")
    foreach(_targets_name IN LISTS _targets_names)
      set("_targets_before_${_targets_name}" "${${_targets_name}}")
    endforeach()
    # A package that installs a library has to name the packages that its consumers need, so
    # remember these calls and what they brought. See _targets_settle_package().
    foreach(_targets_entry IN LISTS cfg_DEPENDENCIES)
      _targets_check_dependency(targets_configure "${_targets_entry}")
    endforeach()
    set(_targets_calls "")
    foreach(_targets_entry IN LISTS cfg_DEPENDENCIES)
      get_directory_property(_targets_known IMPORTED_TARGETS)
      _targets_packages_here(_targets_former)
      set(_targets_paths "${CMAKE_MODULE_PATH}")
      separate_arguments(_targets_words UNIX_COMMAND "${_targets_entry}")
      find_package(${_targets_words} REQUIRED)
      get_directory_property(_targets_found IMPORTED_TARGETS)
      list(REMOVE_ITEM _targets_found "" ${_targets_known})
      _targets_packages_here(_targets_packages)
      list(REMOVE_ITEM _targets_packages "" ${_targets_former})
      # Those with a Find module that the project had itself. The package can bring other ones.
      set(_targets_modules "")
      foreach(_targets_path IN LISTS _targets_paths)
        foreach(_targets_name IN LISTS _targets_packages)
          if(EXISTS "${_targets_path}/Find${_targets_name}.cmake")
            list(APPEND _targets_modules "${_targets_name}")
          endif()
        endforeach()
      endforeach()
      _targets_portable_dependency(_targets_call "${_targets_entry}")
      list(APPEND _targets_calls "${_targets_call}")
      foreach(_targets_item IN LISTS _targets_found)
        set(_targets_item "${PROJECT_BINARY_DIR}_${_targets_item}")
        set_property(GLOBAL PROPERTY "_targets_call_${_targets_item}" "${_targets_call}")
        set_property(GLOBAL PROPERTY "_targets_packages_${_targets_item}" "${_targets_packages}")
        set_property(GLOBAL PROPERTY "_targets_modules_${_targets_item}" "${_targets_modules}")
      endforeach()
    endforeach()
    _targets_index_calls(_targets_calls ${_targets_calls})
    set_property(GLOBAL APPEND PROPERTY "_targets_calls_${PROJECT_BINARY_DIR}" ${_targets_calls})
    get_directory_property(_targets_names VARIABLES)
    list(FILTER _targets_names EXCLUDE REGEX "${_targets_own}")
    foreach(_targets_name IN LISTS _targets_names)
      if((DEFINED "_targets_before_${_targets_name}"
          AND "${${_targets_name}}" STREQUAL "${_targets_before_${_targets_name}}")
         OR (DEFINED CACHE{${_targets_name}}
             AND "${${_targets_name}}" STREQUAL "$CACHE{${_targets_name}}"))
        continue()
      endif()
      set("${_targets_name}" "${${_targets_name}}" PARENT_SCOPE)
    endforeach()
  endif()
endfunction()

function(targets_import_all)
  _targets_source_root(root)
  foreach(folder IN LISTS ARGN)
    get_filename_component(folder "${folder}" ABSOLUTE)
    if(NOT folder STREQUAL root)
      message(FATAL_ERROR
        "targets_import_all imports what is below ${root}, not ${folder}. Choose the folder with "
        "targets_configure(SOURCE_ROOT <folder>).")
    endif()
  endforeach()
  if(NOT IS_DIRECTORY "${root}")
    message(FATAL_ERROR
      "targets_import_all: there is no directory ${root}. Name the one that holds the sources with "
      "targets_configure(SOURCE_ROOT <folder>).")
  endif()
  import_all("${root}")
endfunction()

function(targets_register target rule)
  if(NOT TARGET "${target}")
    message(FATAL_ERROR "targets_register: unknown target ${target}")
  endif()
  set_property(GLOBAL APPEND PROPERTY "_targets_${PROJECT_BINARY_DIR}" "${target}")
  set_property(TARGET "${target}" PROPERTY TARGETS_RULE "${rule}")
endfunction()

function(targets_get_targets)
  cmake_parse_arguments(PARSE_ARGV 0 q "" "OUTPUT;TYPE;UNDER" "")
  _targets_check(targets_get_targets q)
  if(NOT q_OUTPUT)
    message(FATAL_ERROR "targets_get_targets requires OUTPUT")
  endif()
  _targets_property(items GLOBAL PROPERTY "_targets_${PROJECT_BINARY_DIR}")
  set(result "")
  if(q_UNDER)
    get_filename_component(root "${q_UNDER}" ABSOLUTE)
  endif()
  foreach(item IN LISTS items)
    get_target_property(kind "${item}" TARGETS_RULE)
    get_target_property(dir "${item}" SOURCE_DIR)
    if(q_UNDER)
      cmake_path(IS_PREFIX root "${dir}" NORMALIZE inside)
      if(NOT inside)
        continue()
      endif()
    endif()
    if(NOT q_TYPE OR kind STREQUAL q_TYPE)
      list(APPEND result "${item}")
    endif()
  endforeach()
  list(REMOVE_DUPLICATES result)
  set(${q_OUTPUT} "${result}" PARENT_SCOPE)
endfunction()

function(targets_get_dependencies)
  cmake_parse_arguments(PARSE_ARGV 0 q "TRANSITIVE" "TARGET;OUTPUT;VISIBILITY" "")
  _targets_check(targets_get_dependencies q)
  if(NOT q_OUTPUT OR NOT q_TARGET OR (q_VISIBILITY AND NOT q_VISIBILITY MATCHES "^(PUBLIC|PRIVATE)$"))
    message(FATAL_ERROR "targets_get_dependencies requires TARGET, OUTPUT and optional VISIBILITY PUBLIC or PRIVATE")
  elseif(NOT TARGET "${q_TARGET}")
    message(FATAL_ERROR "targets_get_dependencies: there is no target ${q_TARGET} so far.")
  endif()
  get_target_property(queue "${q_TARGET}" NAME)
  set(origin "${queue}")
  set(result "")
  while(queue)
    list(POP_FRONT queue node)
    foreach(prop LINK_LIBRARIES INTERFACE_LINK_LIBRARIES)
      _targets_property(${prop} TARGET "${node}" PROPERTY ${prop})
    endforeach()
    if(q_VISIBILITY STREQUAL "PUBLIC")
      set(edges "${INTERFACE_LINK_LIBRARIES}")
      list(FILTER edges EXCLUDE REGEX "^[$]<LINK_ONLY:")
    else()
      set(edges "${LINK_LIBRARIES}")
      if(q_VISIBILITY STREQUAL "PRIVATE")
        list(REMOVE_ITEM edges ${INTERFACE_LINK_LIBRARIES})
      else()
        list(APPEND edges ${INTERFACE_LINK_LIBRARIES})
      endif()
    endif()
    foreach(edge IN LISTS edges)
      string(REGEX REPLACE "^[$]<LINK_ONLY:([^>]+)>$" "\\1" edge "${edge}")
      if(TARGET "${edge}")
        get_target_property(name "${edge}" NAME)
        if(NOT name STREQUAL origin AND NOT name IN_LIST result)
          list(APPEND result "${name}")
          if(q_TRANSITIVE)
            list(APPEND queue "${name}")
          endif()
        endif()
      endif()
    endforeach()
  endwhile()
  set(${q_OUTPUT} "${result}" PARENT_SCOPE)
endfunction()
