# usage: cmake -Dwork=<folder> -P test_schema_imports.cmake
# Which files a schema imports, whatever its comments, strings and names look like.
cmake_minimum_required(VERSION 3.20)
include("${CMAKE_CURRENT_LIST_DIR}/../../cmake/codegen/schema_inputs.cmake")

function(expect text)
  file(WRITE "${work}/schema" "${text}")
  _targets_schema_imports(names "${work}/schema")
  if(NOT names STREQUAL "${ARGN}")
    string(SUBSTRING "${text}" 0 300 text)
    message(SEND_ERROR "${text}\n  imports [${names}] instead of [${ARGN}]")
  endif()
endfunction()

expect("")
expect("import \"a.proto\";" a.proto)
expect("import 'a.proto';import\"b.proto\";import public\"c/c.proto\"; import option \"d.proto\"; \
import weak  'e.proto';" a.proto b.proto c/c.proto d.proto e.proto)
expect("import\n  public\n  \"a.proto\";\r\nimport \"b.proto\"; // import \"x.proto\"
/* import \"y.proto\"; \" */ import \"c.proto\";" a.proto b.proto c.proto)
expect("import \"a b.proto\"; import \"dir/c-d.v1+2.proto\"; // C:\\\nimport \"e.proto\";"
  "a b.proto" dir/c-d.v1+2.proto e.proto)
expect("native_include \"x.h\"; include \"a.fbs\"; include_it \"b.fbs\"; reinclude \"c.fbs\";" a.fbs)
expect("message A { string import = 1; string include = 2 [default = \"x\"]; }")

# A string can hold what begins a comment, and a comment what begins a string.
expect("option x = { get: \"/v1/{name=shelves/*}\" }; import \"a.proto\"; option y = \"*/\"; // it's
import \"b.proto\";" a.proto b.proto)
expect("option x = \"say \\\"import 'x.proto'\\\" \"; import /* why */ \"a.proto\"; string s = 'it\\'s \"';
import \"b.proto\";" a.proto b.proto)
expect("/***/ import \"a.proto\"; /**/ import \"b.proto\"; /* ** * **/ import \"c.proto\";"
  a.proto b.proto c.proto)

# Long texts take neither much time nor much memory.
string(REPEAT " * A long comment with many words, and import \"nothing.proto\" in it.\n" 3000 comment)
string(REPEAT "*" 100000 stars)
string(REPEAT "  string field = 1 [(x) = \"text with words and 'quotes' /* in it\"];\n" 2000 fields)
expect("/*\n${comment}*/\nimport \"a.proto\";\n/*${stars}*/\nmessage A {\n${fields}}\nimport \"b.proto\";"
  a.proto b.proto)
