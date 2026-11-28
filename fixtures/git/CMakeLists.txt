cmake_minimum_required(VERSION 3.27)
project(vroom_source LANGUAGES CXX)

add_library(vroom_source STATIC source.cpp)
target_include_directories(vroom_source PUBLIC "${CMAKE_CURRENT_SOURCE_DIR}")
target_link_libraries(vroom_source PRIVATE vroom_native)

# The parent smoke package must exclude this dependency's install rule.
install(FILES source.h DESTINATION include/vroom-source)
