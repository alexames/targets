cmake_minimum_required(VERSION 3.20)
file(REMOVE_RECURSE "${work}")
set(source "${work}/source é")
if(CMAKE_HOST_WIN32 AND CMAKE_VERSION VERSION_LESS 3.21)
  set(source "${work}/source e")  # CMake does not find it again by the other name.
endif()
set(build "${work}/build")
set(log "${work}/log")
file(COPY "${CMAKE_CURRENT_LIST_DIR}/" DESTINATION "${source}")

function(run)
  execute_process(COMMAND ${ARGN} RESULT_VARIABLE result OUTPUT_VARIABLE printed ERROR_VARIABLE printed)
  if(NOT result EQUAL 0)
    message(FATAL_ERROR "${ARGN}: ${result}\n${printed}")
  endif()
  set(printed "${printed}" PARENT_SCOPE)
endfunction()

# Build, and check which tools ran. Each one has its own log, because they can run at the same time.
function(build expected)
  file(REMOVE_RECURSE "${log}")
  file(MAKE_DIRECTORY "${log}")
  run("${CMAKE_COMMAND}" --build "${build}" --config Release)
  file(GLOB files "${log}/*")
  set(ran "")
  foreach(file IN LISTS files)
    file(STRINGS "${file}" names)
    list(APPEND ran ${names})
  endforeach()
  if(NOT ran STREQUAL expected)
    message(SEND_ERROR "${ARGN}: ran '${ran}', expected '${expected}'\n${printed}")
  endif()
  # What follows can change an input. Some filesystems and Make tell times apart by the second.
  execute_process(COMMAND "${CMAKE_COMMAND}" -E sleep 1.1)
endfunction()

function(expect path content)
  file(READ "${build}/${path}" actual)
  if(NOT actual STREQUAL content)
    message(SEND_ERROR "${path} is '${actual}', expected '${content}'")
  endif()
endfunction()

# Check what the program prints, which comes from generated code and from generated data. ARGN is
# the program, if it is not the one of the build tree.
function(expect_program expected)
  set(program "${ARGN}")
  if(NOT program)
    file(READ "${build}/main-Release" program)
  endif()
  get_filename_component(directory "${program}" DIRECTORY)
  run("${CMAKE_COMMAND}" -E chdir "${directory}" "${program}")
  if(NOT printed STREQUAL expected)
    message(SEND_ERROR "The program printed '${printed}', expected '${expected}'")
  endif()
endfunction()

run("${CMAKE_COMMAND}" -S "${source}" -B "${build}" "-Drepo=${repo}" "-Dlog=${log}"
  -DCMAKE_BUILD_TYPE=Release)
build("color;include;join;shape;split" first build)
expect(count.txt 5)
expect(counted.txt 1)
expect(copies/found.txt "first\npart\n")
expect(copies/deep/other.txt "")
expect(listed.txt "pages one.txt\npages two.txt\n")
expect(by_path.txt "")
expect(both/a.txt "")
expect(both/b.txt "")
expect(values.txt [=[
''
'a;b'
'\\n'
'\\d+'
'${NAME}'
'C:\\Program Files'
'two\nlines'
'\\d${NAME}'
]=])
expect_program("myRed myRound; page one; page two; -; first part; found")
build("" no change)
run("${CMAKE_CTEST_COMMAND}" --test-dir "${build}" -C Release --no-tests=error --output-on-failure)
file(WRITE "${source}/enums/color.txt" "Red Blue")
build("color;join" one of two inputs)
expect_program("myRed myRound; page one; page two; -; first part; found")
file(WRITE "${source}/a part.txt" "other part")
build("include" a file that only the tool knows)
expect(copies/found.txt "first\nother part\n")
file(WRITE "${source}/pages.txt" "one\nthree\n")
build("split" other files in a folder)
expect(listed.txt "pages one.txt\npages three.txt\n")
expect_program("myRed myRound; page one; -; page three; first other part; found")
file(REMOVE "${build}/joined Release.txt")
build("join" a lost output)
file(APPEND "${source}/make_enum.py" "\n# A comment\n")
# Only Ninja can tell that a file kept its time.
file(STRINGS "${build}/CMakeCache.txt" generator REGEX "^CMAKE_GENERATOR:.*Ninja")
if(generator)
  build("color;shape" an equal result)
else()
  build("color;join;shape" an equal result)
endif()
build("" at the end)

# A configuration does not keep what another one has made.
file(STRINGS "${build}/CMakeCache.txt" several REGEX "^CMAKE_CONFIGURATION_TYPES:")
if(several)
  foreach(config Debug Release Debug Release)
    run("${CMAKE_COMMAND}" --build "${build}" --config ${config} --target Configured)
    expect(configured.txt "'${config}'\n'configured/${config}'\n")
    file(GLOB made RELATIVE "${build}/configured" "${build}/configured/*")
    if(NOT made STREQUAL config)
      message(SEND_ERROR "The folder has ${made}, expected ${config}")
    endif()
  endforeach()
endif()
run("${CMAKE_COMMAND}" --install "${build}" --config Release --prefix "${work}/installed")
file(GLOB program "${work}/installed/bin/Main*")
expect_program("myRed myRound; page one; -; page three; first other part; found" "${program}")
