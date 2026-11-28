add_library(vroom_platform STATIC IMPORTED GLOBAL)
set_target_properties(vroom_platform PROPERTIES
    IMPORTED_LOCATION "${CMAKE_CURRENT_SOURCE_DIR}/lib/libvroom_platform.a")
