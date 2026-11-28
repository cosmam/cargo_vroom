include_guard(GLOBAL)

function(_cargo_query output)
    find_program(CARGO_DEPENDENCIES_PYTHON NAMES python3.12 python3 REQUIRED)
    execute_process(
        COMMAND "${CARGO_DEPENDENCIES_PYTHON}"
                "${CMAKE_CURRENT_FUNCTION_LIST_DIR}/../scripts/download.py" ${ARGN}
        OUTPUT_VARIABLE result
        OUTPUT_STRIP_TRAILING_WHITESPACE
        COMMAND_ERROR_IS_FATAL ANY
    )
    set("${output}" "${result}" PARENT_SCOPE)
endfunction()

# Use a build-owned metadata file, also when called from an install or CPack script.
function(cargo_resolve)
    cmake_parse_arguments(PARSE_ARGV 0 arg
        "NO_DEFAULT_FEATURES;ALL_FEATURES;OFFLINE;FROZEN"
        "MANIFEST;OUTPUT" "FEATURES;EXCLUSIVE")
    if(arg_UNPARSED_ARGUMENTS OR arg_KEYWORDS_MISSING_VALUES)
        message(FATAL_ERROR "Invalid cargo_resolve arguments: ${ARGN}")
    endif()
    if(NOT arg_MANIFEST)
        set(arg_MANIFEST "${CMAKE_SOURCE_DIR}/Cargo.toml")
    endif()
    if(NOT arg_OUTPUT)
        set(arg_OUTPUT "${CMAKE_CURRENT_BINARY_DIR}/cargo-metadata.json")
    endif()
    set(options --manifest "${arg_MANIFEST}")
    foreach(flag IN ITEMS NO_DEFAULT_FEATURES ALL_FEATURES OFFLINE FROZEN)
        if(arg_${flag})
            string(TOLOWER "${flag}" flag_option)
            string(REPLACE "_" "-" flag_option "${flag_option}")
            list(APPEND options "--${flag_option}")
        endif()
    endforeach()
    if(arg_FEATURES)
        list(JOIN arg_FEATURES "," features)
        list(APPEND options --features "${features}")
    endif()
    if(arg_EXCLUSIVE)
        list(APPEND options --exclusive ${arg_EXCLUSIVE})
    endif()
    _cargo_query(metadata ${options})
    file(WRITE "${arg_OUTPUT}" "${metadata}\n")
    set(CARGO_METADATA "${arg_OUTPUT}" PARENT_SCOPE)
endfunction()

function(cargo_get_path package output)
    _cargo_query(path --from-metadata "${CARGO_METADATA}" --package "${package}")
    set("${output}" "${path}" PARENT_SCOPE)
endfunction()

# List the packages that expose CMake libraries. Other graph nodes are data only.
function(cargo_make_available)
    _cargo_query(paths --from-metadata "${CARGO_METADATA}" --libraries ${ARGV})
    string(JSON length LENGTH "${paths}")
    math(EXPR last "${length} - 1")
    foreach(index RANGE 0 "${last}")
        string(JSON path GET "${paths}" "${index}")
        string(SHA256 key "${path}")
        get_property(integrated GLOBAL PROPERTY "_cargo_source_${key}")
        if(NOT integrated)
            if(NOT EXISTS "${path}/CMakeLists.txt")
                message(FATAL_ERROR "Cargo library has no CMakeLists.txt: ${path}")
            endif()
            set_property(GLOBAL PROPERTY "_cargo_source_${key}" TRUE)
            add_subdirectory("${path}" "${CMAKE_BINARY_DIR}/_cargo/${key}" EXCLUDE_FROM_ALL)
        endif()
    endforeach()
endfunction()
