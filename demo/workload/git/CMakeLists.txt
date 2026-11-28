add_library(vroom_routes STATIC routes.cpp)
target_include_directories(vroom_routes PUBLIC "${CMAKE_CURRENT_SOURCE_DIR}")
target_link_libraries(vroom_routes PRIVATE vroom_units)
install(FILES routes.h DESTINATION include)
