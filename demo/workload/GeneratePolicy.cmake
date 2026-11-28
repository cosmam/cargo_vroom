function(vroom_generate_policy target generator input)
    set(output "${CMAKE_CURRENT_BINARY_DIR}/policy.cpp")
    add_custom_command(OUTPUT "${output}"
        COMMAND "${generator}" "${input}" "${output}"
        DEPENDS "${generator}" "${input}"
        VERBATIM)
    target_sources("${target}" PRIVATE "${output}")
endfunction()
