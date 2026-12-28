# A project with libraries, programs, data and generated files, which it installs in one of
# these ways:
#
#   full    one targets_package() call with everything that this rule offers
#   simple  the libraries and one program with targets_package()
#   short   the same with INSTALL on each rule
cmake_minimum_required(VERSION 3.20)
project(Engine VERSION ${version} LANGUAGES CXX)
include("${repo}/cmake/Targets.cmake")
set(dependencies "numbers CONFIG" "hidden CONFIG")
if(NOT mode STREQUAL "full")
  # The package that provides Marks::marks. CMake 3.20 knows it only by the same name.
  set(marks punctuation)
  if(CMAKE_VERSION VERSION_LESS 3.21)
    set(marks Marks)
  endif()
  list(APPEND dependencies ${marks})
endif()
targets_configure(SOURCE_ROOT Source HEADER_DIR . CXX_STANDARD 17 DEPENDENCIES ${dependencies})
find_package(letters CONFIG REQUIRED)
find_package(punctuation CONFIG REQUIRED)
find_package(glue CONFIG REQUIRED)
set(scan "")
if(CMAKE_VERSION VERSION_GREATER_EQUAL 3.21)
  set(scan RUNTIME_DEPENDENCIES AUTO)
endif()

if(mode STREQUAL "short")
  set(install INSTALL)
  targets_import_all()
elseif(mode STREQUAL "simple")
  targets_package(NAME Engine
    LIBRARIES Engine::Core::Core Engine::Math::Math Engine::Traits::Traits
    BINARIES Engine::App::App)
else()
  # The package is declared later.
  targets_package_files(PACKAGE Engine COMPONENT Development FILES INTO share/extra/notes notes/api.txt)
  targets_package(
    NAME Engine
    LIBRARIES Engine::Core::Core Engine::Math::Math Engine::Traits::Traits
    BINARIES
      Engine::App::App
      Engine::Viewer::Viewer
      INTO tools Engine::Packer::Packer glue::gluer
      INTO lib/plugins Engine::Plugin::Plugin
    ${scan}
    FILES
      notes/news.txt
      INTO share/extra Engine::Assets::Tables Engine::Assets::Pages
      WINDOWS system.txt
      DEFAULT INTO share/unix system.txt
    DIRECTORIES
      INTO share/extra assets
      INTO share/template template/
    PROGRAMS scripts/run.sh
    EXCLUDE "*.psd"
    DEPENDENCIES punctuation
    LICENSE LICENSE
    README README
    ARCHIVES ZIP
  )
endif()
