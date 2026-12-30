cmake_minimum_required(VERSION 3.20)
file(REMOVE_RECURSE "${work}")
execute_process(COMMAND "${CMAKE_COMMAND}" -S "${CMAKE_CURRENT_LIST_DIR}" -B "${work}"
  -DCMAKE_BUILD_TYPE=Release COMMAND_ERROR_IS_FATAL ANY)
file(STRINGS "${work}/CMakeCache.txt" generator REGEX "^CMAKE_GENERATOR:")
# Report every violation of one build, rather than stop at the first.
set(keep_going "")
if(generator MATCHES "Ninja")
  set(keep_going -- -k 0)
elseif(generator MATCHES "Makefiles")
  set(keep_going -- -k)
endif()

function(build item)
  if(generator MATCHES "NMake" AND EXISTS "${work}/${item}.txt")
    file(READ "${work}/${item}.txt" item)  # It only goes on with what the command line names.
  endif()
  execute_process(COMMAND "${CMAKE_COMMAND}" --build "${work}" --target ${item} --config Release ${ARGN}
    RESULT_VARIABLE result OUTPUT_VARIABLE out ERROR_VARIABLE err)
  set(result "${result}" PARENT_SCOPE)
  # Ninja and MSBuild wrap or repeat long lines, so compare without line breaks.
  string(REGEX REPLACE "[\r\n]+" " " log "${out} ${err}")
  # These paths can have spaces.
  string(REPLACE "${work}" "work" log "${log}")
  string(REPLACE "${CMAKE_CURRENT_LIST_DIR}" "here" log "${log}")
  set(log "${log}" PARENT_SCOPE)
endfunction()
# Change a file of the project. Some filesystems and Make tell times apart by the second.
function(change name mode text)
  execute_process(COMMAND "${CMAKE_COMMAND}" -E sleep 1.1)
  file(${mode} "${work}/tree/${name}" "${text}")
endfunction()
function(expect)
  foreach(pattern IN LISTS ARGN)
    if(NOT log MATCHES "${pattern}")
      message(FATAL_ERROR "Expected ${pattern} in ${log}")
    endif()
  endforeach()
endfunction()

build(Passing)
if(result OR log MATCHES "Multiple include guards")
  message(FATAL_ERROR "Passing: ${log}")
endif()

# An edited header rebuilds its users without another configure.
file(READ "${work}/configures" before)
change(dual/one.h APPEND "struct Another {};\n")
build(Dual)
file(READ "${work}/configures" after)
if(result OR NOT before STREQUAL after)
  message(FATAL_ERROR "A header edit ran CMake again or failed: ${before} ${after} ${log}")
endif()

# An edited source is checked again.
file(READ "${work}/tree/ok.cpp" source)
change(ok.cpp APPEND "#include \"rogue.h\"\n")
build(Good)
if(NOT result)
  message(FATAL_ERROR "A new include line went unnoticed: ${log}")
endif()
expect("ok[.]cpp[(:]2[)]?: error ?: Good includes rogue[.]h: undeclared file")
change(ok.cpp WRITE "${source}")
build(Good)
if(result)
  message(FATAL_ERROR "The error stays: ${log}")
endif()

build(Failing ${keep_going})
if(NOT result)
  message(FATAL_ERROR "The violations built: ${log}")
endif()
expect("Transitive includes leaf[.]h: [^ ]+ requires a direct PRIVATE dependency on Policy::Leaf"
  "Rogue includes rogue[.]h: undeclared file"
  "Macro includes rogue[.]h: undeclared file"
  "Escape includes private[.]h: private file [^ ]+ belongs to Leaf"
  "PublicLeak includes ../private[.]h: public header includes its own private file"
  "WrongScope includes leaf[.]h: [^ ]+ requires a direct PUBLIC dependency on Policy::Leaf"
  "Neighbor includes undeclared[.]h: undeclared file"
  "PlainMissing includes third_party/zip/zip[.]h: [^ ]+ requires a direct dependency on zip"
  "PlainScope includes ../third_party/zip/zip[.]h: [^ ]+ requires a direct PUBLIC dependency on zip"
  "shadow[.]cpp[(:]2[)]?: error ?: Shadow includes config[.]h: undeclared file [^ ]+hoarder/config[.]h[.] Declare it in SOURCES of Policy::Hoarder[.] It takes the place of [^ ]+settings/config[.]h of Policy::Settings[.]"
  "standard[.]cpp[(:]2[)]?: error ?: Standard includes version: [^ ]+hoarder/version takes the place of the standard header <version>"
  "Ambiguous includes backend[.]h: ambiguous include, of [^ ]+here/backend[.]h of Policy::BackendHere or [^ ]+elsewhere/backend[.]h of Policy::BackendElsewhere"
  "OldMissing includes old[.]h: undeclared file [^ ]+ Declare it in SOURCES[^,]*, or depend on old[.]"
  "ByInclude includes one[.]h: [^ ]+one[.]h requires a direct PRIVATE dependency on several"
  "ByOption includes one[.]h: [^ ]+one[.]h requires a direct PRIVATE dependency on several"
  "UncheckedMissing includes unchecked/undeclared[.]h: [^ ]+ requires a direct PRIVATE dependency on Unchecked::Unchecked")

# Visual Studio and Xcode run no compiler launcher, and NMake hides what cl includes, so only these
# generators follow a compile. Before CMake 3.25, launchers are the same for all configurations.
if(generator MATCHES "Makefiles|Ninja" AND NOT generator MATCHES "NMake" AND
   NOT (generator MATCHES "Multi-Config" AND CMAKE_VERSION VERSION_LESS 3.25))
  build(FailingCompile ${keep_going})
  if(NOT result)
    message(FATAL_ERROR "The violations that only a compile shows built: ${log}")
  endif()
  expect("command[.]cpp: error ?: Command includes rogue[.]h: undeclared file"
    "command[.]c: error ?: CommandOfC includes rogue[.]h: undeclared file"
    "compile[.]cpp: error ?: PlatformCompiled includes elsewhere[.]h: [^ ]+ is declared for another platform or configuration"
    "compile[.]cpp: error ?: PlatformCompiled includes never[.]h: [^ ]+ is declared for another platform or configuration"
    "pch_rogue[.]h[(:]2[)]?: error ?: PrecompiledRogue includes rogue[.]h: undeclared file")
endif()
file(READ "${work}/compiler" compiler)
if(compiler STREQUAL "GNU")
  build(Guards)
  if(result OR NOT log MATCHES "warning: #warning visible" OR log MATCHES "Multiple include guards")
    message(FATAL_ERROR "Expected the warning without the trace's advice: ${log}")
  endif()
endif()

# The users of a header notice that it is private now.
execute_process(COMMAND "${CMAKE_COMMAND}" -Dmoved=ON "${work}" COMMAND_ERROR_IS_FATAL ANY)
foreach(user MovedLabel MovedExpression MovedNative)
  build(${user})
  if(NOT result)
    message(FATAL_ERROR "${user} still builds: ${log}")
  endif()
  expect("${user} includes moved[.]h: private file [^ ]+ belongs to Moving")
endforeach()

build(targets_audit)
if(NOT result)
  message(FATAL_ERROR "The audit passed: ${log}")
endif()
expect("Transitive includes leaf[.]h" "Rogue includes rogue[.]h")
