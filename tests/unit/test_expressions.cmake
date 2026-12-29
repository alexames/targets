# usage: cmake -P test_expressions.cmake
# What the rules can read from a generator expression while CMake configures the project.
cmake_minimum_required(VERSION 3.20)
include("${CMAKE_CURRENT_LIST_DIR}/../../cmake/core/properties.cmake")
include("${CMAKE_CURRENT_LIST_DIR}/../../cmake/core/output_paths.cmake")
include("${CMAKE_CURRENT_LIST_DIR}/../../cmake/core/expressions.cmake")
set(CMAKE_SYSTEM_NAME Linux)
set(CMAKE_CXX_COMPILER_ID GNU)
set(CMAKE_CXX_COMPILER_VERSION 13.3)
set(CMAKE_CXX_COMPILER_FRONTEND_VARIANT GNU)
set(CMAKE_C_COMPILER_ID Clang)

function(compare text actual expected)
  if(NOT "${actual}" STREQUAL "${expected}")
    message(SEND_ERROR "${text}\n  gives [${actual}]\n  instead of [${expected}]")
  endif()
endfunction()

# A question mark is in front of what depends on a condition that is still open, and a star stands
# for a value that is not known yet or is in front of the target that has it.
function(reduce text expected)
  _targets_reduce_expressions(actual "${text}")
  compare("${text}" "${actual}" "${expected}")
endfunction()
reduce("" "")
reduce("a::a;b" "a::a;b")
reduce("-Wl,--foo=<x>" "-Wl,--foo=<x>")
reduce("$<$<BOOL:OFF>:x>;$<$<BOOL:>:x>;$<$<BOOL:foo-NOTFOUND>:x>" ";;")
reduce("$<$<BOOL:Yes>:x;y>" "x;y")
reduce("$<$<NOT:$<BOOL:OFF>>:x>" "x")
reduce("$<$<PLATFORM_ID:Windows>:x>;$<$<PLATFORM_ID:Windows,Linux>:y>" ";y")
reduce("$<$<STREQUAL:$<PLATFORM_ID>,Linux>:x>;$<$<STREQUAL:ON,OFF>:y>" "x;")
reduce("$<$<CONFIG:Debug>:x;y>" "?x;?y")
reduce("$<$<NOT:$<CONFIG:Debug>>:x>" "?x")
reduce("$<$<AND:$<CONFIG:Debug>,$<BOOL:OFF>>:x>;$<$<AND:$<CONFIG:Debug>,$<BOOL:ON>>:y>" ";?y")
reduce("$<$<OR:$<CONFIG:Debug>,1>:x>;$<$<OR:$<CONFIG:Debug>,0>:y>;$<$<OR:0,0>:z>" "x;?y;")
reduce("$<$<AND:1,1>:x>" "x")
reduce("$<IF:$<CONFIG:Debug>,x,y>" "?x;?y")
reduce("$<IF:$<BOOL:ON>,x,y>;$<IF:$<BOOL:OFF>,x,y>" "x;y")
reduce("$<BUILD_INTERFACE:$<$<CONFIG:Debug>:x>>;$<INSTALL_INTERFACE:/y>" ";/y")
reduce("$<LINK_ONLY:$<$<CONFIG:Debug>:x>>;$<LINK_LIBRARY:WHOLE_ARCHIVE,y>" "?x;WHOLE_ARCHIVE,y")
reduce("$<$<$<CONFIG:Debug>:1>:x>" "?x")
reduce("$<$<TARGET_EXISTS:x>:x>;$<$<COMPILE_LANGUAGE:CXX>:-I/y>" "?x;?-I/y")
reduce("/gen/$<CONFIG>/value.h" "/gen/*/value.h")
reduce("$<INSTALL_INTERFACE:$<INSTALL_PREFIX>/include>;$<$<CONFIG:Debug>:/x/$<CONFIG>>" "*/include;?/x/*")
reduce("$<TARGET_FILE:x>;$<TARGET_NAME:y>;$<TARGET_PROPERTY:v::v,INTERFACE_INCLUDE_DIRECTORIES>"
  "*x;y;*v::v,INTERFACE_INCLUDE_DIRECTORIES")
reduce("$<$<STREQUAL:$<TARGET_PROPERTY:TYPE>,EXECUTABLE>:x>;$<$<BOOL:$<TARGET_PROPERTY:FLAG>>:y>" "?x;?y")
reduce("$<$<NOT:$<STREQUAL:$<TARGET_PROPERTY:TYPE>,EXECUTABLE>>:x>" "?x")
reduce("$<TARGET_NAME_IF_EXISTS:x::x>;$<GENEX_EVAL:y>;$<JOIN:v;w,$<SEMICOLON>>" "?x::x;?y;?v;?w;?;?")

function(know_compiler text expected)
  _targets_known_compiler(actual "${text}")
  compare("${text}" "${actual}" "${expected}")
endfunction()
know_compiler("a.cpp;$<$<CXX_COMPILER_ID:GNU,Clang>:gcc.cpp>" "a.cpp;$<1:gcc.cpp>")
know_compiler("$<$<CXX_COMPILER_ID:MSVC>:cl.cpp>;$<$<C_COMPILER_ID:Clang>:clang.c>" "$<0:cl.cpp>;$<1:clang.c>")
know_compiler("$<$<VERSION_LESS:$<CXX_COMPILER_VERSION>,14>:$<CXX_COMPILER_ID>.cpp>" "$<$<VERSION_LESS:13.3,14>:GNU.cpp>")
know_compiler("$<$<CONFIG:Debug>:x>" "$<$<CONFIG:Debug>:x>")
know_compiler("$<$<CXX_COMPILER_VERSION:13.3.0>:x>;$<CXX_COMPILER_VERSION:13>" "$<1:x>;0")
know_compiler("$<$<CXX_COMPILER_FRONTEND_VARIANT:GNU>:x>" "$<1:x>")

# An expression with a list inside is one entry again.
function(join text)
  _targets_whole_expressions(actual ${text})
  set(entries "")
  foreach(entry IN LISTS actual)
    string(APPEND entries "[${entry}]")
  endforeach()
  compare("${text}" "${entries}" "${ARGN}")
endfunction()
join("" "")
join("a;b" "[a][b]")
join("a;$<1:b;c>;d" "[a][$<1:b;c>][d]")
join("$<1:a;$<$<CONFIG:Debug>:b;c>;d>;x/$<CONFIG>;e" "[$<1:a;$<$<CONFIG:Debug>:b;c>;d>][x/$<CONFIG>][e]")
join("<string>;$<1:<vector$<ANGLE-R>;b>;c" "[<string>][$<1:<vector$<ANGLE-R>;b>][c]")
join("a>b;$<1:x" "[a>b][$<1:x]")

# Each file is an entry with its conditions around it.
function(split kind roots text)
  if(kind STREQUAL "ALL")
    set(kind "FILES;VALUES")
  endif()
  foreach(one IN LISTS kind)
    _targets_split_conditions(actual ${one} "${roots}" ${text})
    compare("${one} ${text}" "${actual}" "${ARGN}")
  endforeach()
endfunction()
set(debug "$<CONFIG:Debug>")
# A project can have variables of any name, and entries of the cache.
foreach(name "" 0 1 2)
  set(files_${name} "of the project")
  set(names_${name} "of the project")
endforeach()
foreach(name other file split names root)
  set(${name} "of the project" CACHE STRING "")
endforeach()
split(ALL "" "" "")
split(ALL "" "a;b/$<CONFIG>.txt;<STEM>.h" "a;b/$<CONFIG>.txt;<STEM>.h")
split(ALL "" "$<${debug}:a;b>;c" "$<${debug}:a>;$<${debug}:b>;c")
split(ALL "" "$<${debug}:<STEM>.h;<NAME>>" "$<${debug}:<STEM>.h>;$<${debug}:<NAME>>")
# An empty entry is no file, wherever it is.
split(ALL "" "$<${debug}:;a;;b;>;$<${debug}:>;;$<IF:${debug},,>;c" "$<${debug}:a>;$<${debug}:b>;c")
split(ALL "" "$<1:a;$<${debug}:b;$<0:c;d>>;e>"
  "$<1:a>;$<1:$<${debug}:b>>;$<1:$<${debug}:$<0:c>>>;$<1:$<${debug}:$<0:d>>>;$<1:e>")
split(ALL "" "$<BUILD_INTERFACE:a;b>;$<INSTALL_INTERFACE:c>"
  "$<BUILD_INTERFACE:a>;$<BUILD_INTERFACE:b>;$<INSTALL_INTERFACE:c>")
# An entry stays one value, also with a list as an argument.
split(ALL "" "$<$<IN_LIST:$<CONFIG>,Debug;Release>:a;b>"
  "$<$<IN_LIST:$<CONFIG>,Debug$<SEMICOLON>Release>:a>;$<$<IN_LIST:$<CONFIG>,Debug$<SEMICOLON>Release>:b>")
split(ALL "" "$<FILTER:a;b,INCLUDE,a>" "$<FILTER:a$<SEMICOLON>b,INCLUDE,a>")
set(other "$<NOT:${debug}>")
split(FILES "" "$<IF:${debug},a;b,c>" "$<${debug}:a>;$<${debug}:b>;$<${other}:c>")
split(VALUES "" "$<IF:${debug},a;b,c>" "$<IF:${debug},a,c>;$<${debug}:b>")
split(VALUES "" "$<IF:${debug},a,b;c>" "$<IF:${debug},a,b>;$<${other}:c>")
split(VALUES "" "$<IF:${debug},,b>;$<IF:${debug},a,>" "$<${other}:b>;$<${debug}:a>")
split(VALUES "" "$<IF:${debug},$<1:a;b>,$<IF:0,c,d>>" "$<IF:${debug},$<1:a>,$<IF:0,c,d>>;$<${debug}:$<1:b>>")
split(ALL "" "$<${debug}:<vector$<ANGLE-R>>;<string>;\"a.h\"" "$<${debug}:<vector$<ANGLE-R>>;<string>;\"a.h\"")

# The folder goes in front of what is relative.
split(FILES /r "$<${debug}:a;/b;../c;./d/>;e;$<IF:${debug},f,/g>"
  "$<${debug}:/r/a>;$<${debug}:/b>;$<${debug}:/c>;$<${debug}:/r/d>;/r/e;$<${debug}:/r/f>;$<${other}:/g>")
split(VALUES /r "$<IF:${debug},$<1:a>,b>" "$<IF:${debug},$<1:/r/a>,/r/b>")
foreach(name IN ITEMS "$<CONFIG>/a" "a/$<CONFIG>.txt" "$<LOWER_CASE:$<CONFIG>>.txt" "$<TARGET_FILE_BASE_NAME:x>.txt"
    "$<$<CONFIG:Debug>:d/>a" "$<IF:${debug},d,r>/a.txt")
  split(ALL /r "${name}" "/r/${name}")
endforeach()
split(ALL /r "./$<CONFIG>/a" "/r/$<CONFIG>/a")
split(ALL /r/s "../$<CONFIG>/a" "/r/$<CONFIG>/a")
split(ALL /r/s/t "$<${debug}:.//..//./../x$<CONFIG>.txt>;.x$<CONFIG>" "$<${debug}:/r/x$<CONFIG>.txt>;/r/s/t/.x$<CONFIG>")
foreach(name IN ITEMS "$<TARGET_FILE:x>" "$<TARGET_FILE_DIR:x>/a.txt" "$<TARGET_OBJECTS:x>" "$<${debug}:/d/>a"
    "$<FILTER:$<TARGET_PROPERTY:x,FILES>,INCLUDE,a.txt>" "$<GENEX_EVAL:$<TARGET_PROPERTY:x,FILES>>"
    "$<REMOVE_DUPLICATES:$<TARGET_PROPERTY:x,FILES>>" "$<LOWER_CASE:/A.txt>" "$<INSTALL_INTERFACE:a>")
  split(ALL /r "${name}" "${name}")
  split(ALL /r "$<${debug}:${name}>" "$<${debug}:${name}>")
endforeach()
split(ALL "/r" "$<CONFIG>" "$<$<NOT:$<STREQUAL:$<CONFIG>,>>:/r/$<CONFIG>>")
split(ALL "/r" "$<CONFIG>/" "$<$<NOT:$<STREQUAL:$<CONFIG>,>>:/r/$<CONFIG>>")
split(ALL NONE "$<${debug}:a;$<CONFIG>>;b/$<CONFIG>" "$<${debug}:a>;$<${debug}:$<CONFIG>>;b/$<CONFIG>")

# A slash at the end of a name goes away with the roots, but not one that is part of an argument.
set(name "a/;$<CONFIG>/b//;$<${debug}:c/>;$<${debug}:d,e/>;f$<${debug}:/g/>;/;$<${debug}:C:/>")
split(ALL "" "${name}" "${name}")
split(ALL NONE "a/;$<CONFIG>/b//;$<${debug}:c/;d,e/>;f$<${debug}:/g/>;/;$<${debug}:C:/>"
  "a;$<CONFIG>/b;$<${debug}:c>;$<${debug}:d,e>;f$<${debug}:/g>;/;$<${debug}:C:/>")
split(ALL /r "a/$<IF:${debug},b/,c,d//>;a$<${debug}:/$<CONFIG>/>;a/$<IF:${debug},b$<0:/c/>,$<1:d/>>"
  "/r/a/$<IF:${debug},b,c,d>;/r/a$<${debug}:/$<CONFIG>>;/r/a/$<IF:${debug},b$<0:/c>,$<1:d>>")
split(ALL /r "a$<${debug}:/b/>c$<${debug}:/b/>;$<${debug}:x$<IF:0,/c/,/d/>>"
  "/r/a$<${debug}:/b/>c$<${debug}:/b>;$<${debug}:/r/x$<IF:0,/c,/d>>")
split(VALUES /r "$<IF:${debug},a/,b/>" "$<IF:${debug},/r/a,/r/b>")
split(FILES /r "$<IF:${debug},a/,b/>" "$<${debug}:/r/a>;$<${other}:/r/b>")
# Behind a whole condition, a slash means as little as behind each name in it.
split(VALUES /r "$<IF:${debug},a,b/>/;$<${debug}:c;$<IF:0,d,/e>/>//"
  "$<IF:${debug},/r/a,/r/b>;$<${debug}:/r/c>;$<${debug}:$<IF:0,/r/d,/e>>")
split(FILES /r "$<IF:${debug},a,b/>/;$<${debug}:c;$<0:d>/>//;$<${debug}:>/"
  "$<${debug}:/r/a>;$<${other}:/r/b>;$<${debug}:/r/c>;$<${debug}:$<0:/r/d>>")
split(FOLDERS /r "$<IF:${debug},a,b>/;$<${debug}:/c>/" "/r/$<IF:${debug},a,b>/;$<${debug}:/c>/")
split(ALL "" "$<IF:${debug},a,b>/;$<${debug}:c>//" "$<IF:${debug},a,b>/;$<${debug}:c>//")
split(FOLDERS /r "a/;$<${debug}:b/;c>;$<IF:${debug},d,e/>;f$<${debug}:/g/>"
  "/r/a/;$<${debug}:/r/b/>;$<${debug}:/r/c>;$<${debug}:/r/d>;$<${other}:/r/e/>;/r/f$<${debug}:/g/>")
split(ALL /r/s "$<${debug}:.;./;..;../>" "$<${debug}:/r/s>;$<${debug}:/r/s>;$<${debug}:/r>;$<${debug}:/r>")
split(FOLDERS /r/s "$<${debug}:.;./;..;../>" "$<${debug}:/r/s>;$<${debug}:/r/s/>;$<${debug}:/r>;$<${debug}:/r/>")
foreach(name IN ITEMS "$<${debug}:a/>b" "$<JOIN:a,/>" "$<JOIN:a,b/>" "$<PATH:GET_PARENT_PATH,/a/b/>")
  split(ALL NONE "${name}" "${name}")
  split(ALL /r "a/${name}" "/r/a/${name}")
endforeach()
# The rule that makes a file is looked up by the path without dots.
split(ALL /r "$<${debug}:/a/../b/./c/>;$<${debug}:/a/../$<CONFIG>>" "$<${debug}:/b/c>;$<${debug}:/a/../$<CONFIG>>")
split(FOLDERS /r "$<${debug}:/a/../b/./c/>" "$<${debug}:/b/c/>")

# The first folder that has the file counts, or else the last one.
set(CMAKE_BUILD_TYPE Release)
file(REMOVE_RECURSE "${work}")
foreach(file one/a two/a two/b two/Release/c two/release.txt two/Debug/d "two/f g/x" two/h_release.txt
    one/h_debug.txt two/i.txt one/i_debug.txt "two/[j] release x" two/x/a.txt
    one/x/CMakeLists.txt two/y/CMakeLists.txt)
  file(WRITE "${work}/${file}" "")
endforeach()
set(folders "${work}/one;${work}/two;${work}/three")
foreach(pair "one=a" "two=b" "three=c" "two=$<CONFIG>/c" "three=$<CONFIG>/d" "two=$<LOWER_CASE:$<CONFIG>>.txt"
    "three=$<LOWER_CASE:$<CONFIG>>.md" "two=f g" "three=$<TARGET_NAME:x>.txt"
    "two=h$<IF:${debug},_debug,_release>.txt" "two=i$<${debug}:_debug>.txt" "two=$<$<CONFIG:RELEASE,x>:Release>/c"
    "two=[j] $<$<NOT:${debug}>:release> $<TARGET_FILE_BASE_NAME:x>" "three=j $<TARGET_FILE_BASE_NAME:x>"
    "two=x/$<TARGET_FILE_BASE_NAME:x>.txt" "three=y/$<TARGET_FILE_BASE_NAME:x>.txt")
  string(REGEX MATCH "^([^=]*)=(.*)$" pair "${pair}")
  set(folder "${CMAKE_MATCH_1}")
  set(name "${CMAKE_MATCH_2}")
  split(ALL "${folders}" "$<${debug}:${name}>" "$<${debug}:${work}/${folder}/${name}>")
  if(folder STREQUAL "three")
    split(ALL "${work}/one;NONE" "$<${debug}:${name}>" "$<${debug}:${name}>")
  endif()
endforeach()

# Between two arguments, a comma in the path of the project must not look like the one that separates them.
split(FILES "/a,b" "$<IF:${debug},c.txt,d,e.txt>"
  "$<${debug}:/a$<COMMA>b/c.txt>;$<$<NOT:${debug}>:/a$<COMMA>b/d,e.txt>")
split(VALUES "/a,b" "$<IF:${debug},c.txt,d,e.txt>" "$<IF:${debug},/a$<COMMA>b/c.txt,/a$<COMMA>b/d,e.txt>")
split(ALL "/a,b" "$<${debug}:c$<CONFIG>.txt>;d.txt;e$<CONFIG>.txt"
  "$<${debug}:/a$<COMMA>b/c$<CONFIG>.txt>;/a,b/d.txt;/a,b/e$<CONFIG>.txt")

# What stands in the conditions, and what the values of $<CONFIG> are
function(name_all text)
  _targets_condition_names(actual "${text}")
  compare("${text}" "${actual}" "${ARGN}")
endfunction()
name_all(a.txt a.txt)
name_all("/r/$<CONFIG>/a" "/r/$<CONFIG>/a")
name_all("$<TARGET_FILE:x>" "$<TARGET_FILE:x>")
name_all("$<IF:${debug},/a$<COMMA>b/c,/a$<COMMA>b/$<CONFIG>>" "/a,b/c;/a,b/$<CONFIG>")
name_all("$<${debug}:/r/$<LOWER_CASE:$<CONFIG>>/a>" "/r/$<LOWER_CASE:$<CONFIG>>/a")
name_all("$<IF:${debug},/r/a,$<1:/r/b>>" "/r/a;/r/b")
name_all("$<IF:${debug},/r/a/,/r/$<CONFIG>/>" "/r/a/;/r/$<CONFIG>/")
name_all("$<IF:${debug},a,b>/c.txt" "$<IF:${debug},a,b>/c.txt")
name_all("$<${debug}:$<IF:$<BOOL:x>,a,b>/c.txt>" "$<IF:$<BOOL:x>,a,b>/c.txt")
name_all("$<$<NOT:$<STREQUAL:$<CONFIG>,>>:/r/$<CONFIG>>" "/r/$<CONFIG>")
function(configure_all text)
  _targets_in_configurations(actual "${text}")
  compare("${text}" "${actual}" "${ARGN}")
endfunction()
set(CMAKE_SYSTEM_NAME Linux)
configure_all("a$<CONFIG>-$<PLATFORM_ID>/$<UPPER_CASE:$<CONFIG>>" "aRelease-Linux/RELEASE")
configure_all("$<TARGET_NAME:x>/$<CONFIG>" "x/Release")
configure_all("$<IF:$<CONFIG:debug,release>,a,b>/c" "a/c")
configure_all("$<IF:${debug},/a$<COMMA>b/c,/a$<COMMA>b/d>" "/a,b/d")
configure_all("/a$<COMMA>b/$<TARGET_FILE_BASE_NAME:x>.txt" "/a,b/*.txt")
configure_all("a$<$<AND:$<NOT:${debug}>,$<BOOL:yes>>:_b>$<${debug}:_c>.txt" "a_b.txt")
# A star stands for what is not known.
configure_all("a$<TARGET_FILE_BASE_NAME:x>.txt" "a*.txt")
configure_all("$<$<COMPILE_LANGUAGE:CXX>:b/>c-$<CONFIG>" "*c-Release")
set(CMAKE_BUILD_TYPE "")
configure_all("$<LOWER_CASE:$<CONFIG>>a$<${debug}:_d>$<$<CONFIG:>:_e>" "a_e")

# Each configuration can have the file in another folder.
function(_targets_configurations out)
  set(${out} "Debug;Release;MinSizeRel" PARENT_SCOPE)
endfunction()
configure_all("$<CONFIG>/a" "Debug/a;Release/a;MinSizeRel/a")
configure_all("$<$<NOT:${debug}>:$<CONFIG>/a>" ";Release/a;MinSizeRel/a")
configure_all("$<${debug}:a>" "a;")
configure_all("$<0:a>" "")
set(folders "${work}/one;${work}/two;${work}/three")
set(name "h$<IF:${debug},_debug,_release>.txt")
split(ALL "${folders}" "${name}" "$<IF:$<CONFIG:Release,MinSizeRel>,${work}/two/${name},${work}/one/${name}>")
split(ALL "${folders}" "$<1:${name}>"
  "$<1:$<IF:$<CONFIG:Release,MinSizeRel>,${work}/two/${name},${work}/one/${name}>>")
set(name "$<CONFIG>/c")
split(ALL "${folders}" "${name}"
  "$<IF:$<CONFIG:Release>,${work}/two/$<CONFIG>/c,${work}/three/$<CONFIG>/c>")
split(ALL "${work}/two;NONE" "${name}" "$<IF:$<CONFIG:Release>,${work}/two/$<CONFIG>/c,$<CONFIG>/c>")
split(ALL "${folders}" "a;b" "${work}/one/a;${work}/two/b")
# The name of a file that a rule makes counts more than one with a star.
set(name "i$<TARGET_FILE_BASE_NAME:x>.txt")
split(ALL "${folders}" "${name}" "${work}/one/${name}")
set_property(GLOBAL PROPERTY "_targets_made_by_${work}/three/${name}" Rule)
split(ALL "${folders}" "${name}" "${work}/three/${name}")
set_property(GLOBAL PROPERTY "_targets_made_by_${work}/three/a" Rule)
split(ALL "${folders}" "a" "${work}/one/a")
