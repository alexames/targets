genrule(TARGET Tables TOOL cmake FOR_EACH words/en.txt words/de.txt OUTPUTS tables/<NAME>
  ARGUMENTS -E copy <INPUT> <OUTPUT>)
genrule(TARGET Pages TOOL make_pages.cmake OUTPUT_DIRECTORIES pages ARGUMENTS <OUTPUT_DIRECTORY>)
