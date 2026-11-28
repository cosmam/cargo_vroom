cmake_minimum_required(VERSION 3.27)
project(vroom_demo VERSION 1.0.0 LANGUAGES C CXX)

include(cmake/CargoDependencies.cmake)
option(BUILD_TESTING "Build the GoogleTest quote tests" OFF)
option(ENABLE_COVERAGE "Instrument the quote engine with GCC coverage" OFF)
include(CTest)

set(VROOM_PLATFORM auto CACHE STRING "Native variant: auto, host, rhel8 or rhel9")
set_property(CACHE VROOM_PLATFORM PROPERTY STRINGS auto host rhel8 rhel9)
set(platform "${VROOM_PLATFORM}")
if(platform STREQUAL "auto")
    set(platform host)
    if(EXISTS /etc/os-release)
        file(STRINGS /etc/os-release distribution REGEX "^(ID|ID_LIKE|VERSION_ID)=")
        string(JOIN "\n" distribution ${distribution})
        if(distribution MATCHES "(^|\n)(ID|ID_LIKE)=\"?(rhel|rocky|almalinux|centos)([ \"\n]|$)"
           AND distribution MATCHES "(^|\n)VERSION_ID=\"?([89])([.\"\n]|$)")
            set(platform "rhel${CMAKE_MATCH_2}")
        endif()
    endif()
endif()

set(features build)
if(BUILD_TESTING)
    list(APPEND features test)
endif()
if(platform MATCHES "^rhel[89]$")
    list(APPEND features "${platform}")
elseif(NOT platform STREQUAL "host")
    message(FATAL_ERROR "Choose one VROOM_PLATFORM: auto, host, rhel8 or rhel9")
endif()

cargo_resolve(NO_DEFAULT_FEATURES FEATURES ${features}
    EXCLUSIVE vroom-demo-rhel8 vroom-demo-rhel9)
cargo_make_available(vroom-demo-static vroom-demo-source)
if(platform STREQUAL "host")
    add_library(vroom_platform STATIC demo/workload/native/platform.c)
    target_compile_definitions(vroom_platform PRIVATE VROOM_PLATFORM_NAME="host")
else()
    cargo_make_available("vroom-demo-${platform}")
endif()

cargo_get_path(vroom-demo-shared shared)
file(SHA256 "${shared}/payload.tar" shared_hash)
set(shared_layout "${CMAKE_CURRENT_BINARY_DIR}/shared/${shared_hash}")
if(NOT EXISTS "${shared_layout}")
    file(MAKE_DIRECTORY "${CMAKE_CURRENT_BINARY_DIR}/shared")
    find_program(PYTHON312 python3.12 REQUIRED)
    execute_process(COMMAND "${PYTHON312}" "${CMAKE_CURRENT_SOURCE_DIR}/scripts/unpack.py"
        "${shared}/payload.tar" "${shared_layout}" COMMAND_ERROR_IS_FATAL ANY)
endif()
add_library(vroom_fees SHARED IMPORTED)
set_target_properties(vroom_fees PROPERTIES
    IMPORTED_LOCATION "${shared_layout}/lib/libvroom_fees.so"
    INTERFACE_INCLUDE_DIRECTORIES "${shared_layout}/include")

set(workload "${CMAKE_CURRENT_SOURCE_DIR}/demo/workload")
cargo_get_path(vroom-demo-cmake utilities)
cargo_get_path(vroom-demo-generator generator)
include("${utilities}/cmake/GeneratePolicy.cmake")
add_library(vroom_quote STATIC "${workload}/app/quote.cpp")
target_link_libraries(vroom_quote PUBLIC vroom_rates vroom_fees vroom_routes)
vroom_generate_policy(vroom_quote "${generator}/bin/generate-policy" "${workload}/resources/surcharge.txt")

add_executable(vroom-quote "${workload}/app/main.cpp")
target_compile_features(vroom-quote PRIVATE cxx_std_17)
target_link_libraries(vroom-quote PRIVATE vroom_quote vroom_platform)
set_target_properties(vroom-quote PROPERTIES INSTALL_RPATH "$ORIGIN/../lib")

if(BUILD_TESTING)
    set(BUILD_GMOCK OFF)
    set(INSTALL_GTEST OFF)
    cargo_make_available(vroom-demo-googletest)
    cargo_get_path(vroom-demo-test-data test_data)
    add_executable(quote-test "${workload}/app/quote_test.cpp")
    target_link_libraries(quote-test PRIVATE vroom_quote GTest::gtest_main)
    target_compile_definitions(quote-test PRIVATE "VROOM_TEST_DATA=\"${test_data}/share/quotes.txt\"")
    include(GoogleTest)
    gtest_discover_tests(quote-test)
endif()

set(hooks "${CMAKE_CURRENT_SOURCE_DIR}/demo/cmake")
set(input_check "${CMAKE_CURRENT_BINARY_DIR}/check-inputs.cmake")
configure_file("${hooks}/check-inputs.cmake.in" "${input_check}" @ONLY)
if(ENABLE_COVERAGE)
    if(NOT BUILD_TESTING OR NOT CMAKE_CXX_COMPILER_ID STREQUAL "GNU")
        message(FATAL_ERROR "Coverage requires BUILD_TESTING=ON and GCC")
    endif()
    target_compile_options(vroom_quote PRIVATE --coverage)
    target_link_options(vroom_quote INTERFACE --coverage)
    configure_file("${hooks}/coverage.cmake.in" coverage.cmake @ONLY)
    add_custom_target(coverage
        COMMAND "${CMAKE_CTEST_COMMAND}" --output-on-failure -C "$<CONFIG>"
        COMMAND "${CMAKE_COMMAND}" -P "${CMAKE_CURRENT_BINARY_DIR}/coverage.cmake"
        DEPENDS quote-test VERBATIM)
endif()

# Force a relink on Cargo input or variant changes, and guard deferred install from
# a configure-only run that would otherwise reuse the previously linked executable.
set(link_inputs "${CMAKE_CURRENT_BINARY_DIR}/link-inputs.txt")
file(CONFIGURE OUTPUT "${link_inputs}" CONTENT "${CARGO_INPUT_IDENTITY}\n${platform}\n" @ONLY)
set_property(TARGET vroom-quote APPEND PROPERTY LINK_DEPENDS "${link_inputs}")
add_custom_command(TARGET vroom-quote POST_BUILD
    COMMAND "${CMAKE_COMMAND}" -E copy "${link_inputs}" "$<TARGET_FILE:vroom-quote>.cargo-inputs"
    VERBATIM)
configure_file("${hooks}/check-built.cmake.in" check-built.cmake @ONLY)
set(build_check "${CMAKE_CURRENT_BINARY_DIR}/check-built-$<CONFIG>.cmake")
file(GENERATE OUTPUT "${build_check}" CONTENT
    "set(built_executable [==[$<TARGET_FILE:vroom-quote>]==])\ninclude([==[${CMAKE_CURRENT_BINARY_DIR}/check-built.cmake]==])\n")

configure_file("${hooks}/install.cmake.in" install.cmake @ONLY)
install(SCRIPT "${build_check}")
install(SCRIPT "${CMAKE_CURRENT_BINARY_DIR}/install.cmake")
install(TARGETS vroom-quote RUNTIME DESTINATION bin)
install(DIRECTORY "${shared_layout}/lib/" DESTINATION lib USE_SOURCE_PERMISSIONS)

configure_file("${hooks}/package-config.cmake.in" package-config.cmake @ONLY)
configure_file("${hooks}/package.cmake.in" package.cmake @ONLY)
set(CPACK_PROJECT_CONFIG_FILE "${CMAKE_CURRENT_BINARY_DIR}/package-config.cmake")
set(CPACK_PRE_BUILD_SCRIPTS "${CMAKE_CURRENT_BINARY_DIR}/package.cmake")
set(CPACK_GENERATOR TGZ)
set(CPACK_PACKAGE_FILE_NAME vroom-demo)
include(CPack)
