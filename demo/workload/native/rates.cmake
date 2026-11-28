add_library(vroom_rates STATIC IMPORTED GLOBAL)
set_target_properties(vroom_rates PROPERTIES
    IMPORTED_LOCATION "${CMAKE_CURRENT_SOURCE_DIR}/lib/libvroom_rates.a")
target_include_directories(vroom_rates INTERFACE "${CMAKE_CURRENT_SOURCE_DIR}/include")
target_link_libraries(vroom_rates INTERFACE vroom_units)
