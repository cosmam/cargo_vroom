add_library(vroom_fees SHARED IMPORTED GLOBAL)
set_target_properties(vroom_fees PROPERTIES
    IMPORTED_LOCATION "${CMAKE_CURRENT_SOURCE_DIR}/lib/libvroom_fees.so"
    IMPORTED_SONAME "libvroom_fees.so.1"
    INTERFACE_INCLUDE_DIRECTORIES "${CMAKE_CURRENT_SOURCE_DIR}/include")
install(FILES "${CMAKE_CURRENT_SOURCE_DIR}/include/fees.h" DESTINATION include)
