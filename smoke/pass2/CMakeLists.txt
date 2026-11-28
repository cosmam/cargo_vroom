cmake_minimum_required(VERSION 3.27)
project(vroom_pass2 VERSION 1.0 LANGUAGES CXX)

get_filename_component(VROOM_ROOT "${CMAKE_CURRENT_LIST_DIR}/../.." ABSOLUTE)
include("${VROOM_ROOT}/cmake/CargoDependencies.cmake")
option(BUILD_TESTING "Build the Pass 2 smoke tests" OFF)
include(CTest)

set(VROOM_PLATFORM "" CACHE STRING "Optional Cargo feature rhel8 or rhel9")
set_property(CACHE VROOM_PLATFORM PROPERTY STRINGS "" rhel8 rhel9)
set(features build)
if(BUILD_TESTING)
    list(APPEND features test)
endif()
if(VROOM_PLATFORM)
    if(NOT VROOM_PLATFORM MATCHES "^rhel[89]$")
        message(FATAL_ERROR "VROOM_PLATFORM must be rhel8 or rhel9")
    endif()
    list(APPEND features "${VROOM_PLATFORM}")
endif()
cargo_resolve(MANIFEST "${VROOM_ROOT}/Cargo.toml" NO_DEFAULT_FEATURES
    FEATURES ${features} EXCLUSIVE vroom-platform-rhel8 vroom-platform-rhel9)
cargo_make_available(vroom-source)

add_executable(vroom-smoke main.cpp)
target_link_libraries(vroom-smoke PRIVATE vroom_source)
# Tie the executable to the inputs it was linked with, even after a configure-only run.
set(configured_inputs "${CMAKE_CURRENT_BINARY_DIR}/cargo-configured-inputs.txt")
file(CONFIGURE OUTPUT "${configured_inputs}" CONTENT "${CARGO_INPUT_IDENTITY}" @ONLY)
set_property(TARGET vroom-smoke APPEND PROPERTY LINK_DEPENDS "${configured_inputs}")
add_custom_command(TARGET vroom-smoke POST_BUILD
    COMMAND "${CMAKE_COMMAND}" -E copy "${configured_inputs}" "$<TARGET_FILE:vroom-smoke>.cargo-inputs"
    VERBATIM)

if(BUILD_TESTING)
    cargo_get_path(vroom-tool tool)
    add_test(NAME native COMMAND vroom-smoke)
    add_test(NAME tool COMMAND "${tool}/bin/vroom-tool")
    set_tests_properties(tool PROPERTIES PASS_REGULAR_EXPRESSION "^vroom-tool")
endif()

if(VROOM_PLATFORM)
    cargo_make_available("vroom-platform-${VROOM_PLATFORM}")
    add_executable(vroom-variant variant.cpp)
    target_link_libraries(vroom-variant PRIVATE vroom_variant)
endif()

set(VROOM_CHECK_INPUTS "${CMAKE_CURRENT_BINARY_DIR}/check-inputs.cmake")
configure_file(check-inputs.cmake.in "${VROOM_CHECK_INPUTS}" @ONLY)
configure_file(install.cmake.in install.cmake @ONLY)
install(CODE "set(VROOM_BUILT_EXECUTABLE \"$<TARGET_FILE:vroom-smoke>\")")
install(SCRIPT "${CMAKE_CURRENT_BINARY_DIR}/install.cmake")
install(TARGETS vroom-smoke RUNTIME DESTINATION bin)

# CPack runs ordinary install rules, then stages its additional package payload.
configure_file(package.cmake.in package.cmake @ONLY)
set(CPACK_PROJECT_CONFIG_FILE "${VROOM_CHECK_INPUTS}")
set(CPACK_GENERATOR TGZ)
set(CPACK_PACKAGE_FILE_NAME vroom-pass2)
set(CPACK_PRE_BUILD_SCRIPTS "${CMAKE_CURRENT_BINARY_DIR}/package.cmake")
include(CPack)
