include_guard(GLOBAL)

# Stop if two projects of this build load different versions of Targets. Functions belong to the whole
# build, so each version would replace those of the other. Versions before 0.16 do so without a word.
# They have a function that is gone, and this looks for it once more at the end.
#
# An embedded project gets the variables of the one around it, so this reads the version of the copy
# that this file belongs to.
function(_targets_check_version)
  get_filename_component(folder "${CMAKE_CURRENT_FUNCTION_LIST_DIR}" DIRECTORY)
  include("${folder}/TargetsVersion.cmake")
  set(second "${TARGETS_VERSION} from ${folder}")
  get_cmake_property(first _targets_loaded)
  if(NOT first)
    set(first "${second}")
    set_property(GLOBAL PROPERTY _targets_loaded "${first}")
    if(NOT CMAKE_SCRIPT_MODE_FILE)
      cmake_language(DEFER DIRECTORY "${CMAKE_SOURCE_DIR}" CALL _targets_check_version)
    endif()
  endif()
  if(first MATCHES "^${TARGETS_VERSION} ")
    set(second "")
  endif()
  if(COMMAND _targets_install_target)
    set(second "an older one")
  endif()
  if(second)
    message(FATAL_ERROR
      "This build loads two versions of Targets: ${first}, and ${second}. Let all of its projects "
      "use the same one.")
  endif()
endfunction()
