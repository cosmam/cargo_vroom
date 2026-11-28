cmake_minimum_required(VERSION 3.27)
project(vroom_smoke LANGUAGES CXX)

add_subdirectory("${VROOM_NATIVE_DIR}" native EXCLUDE_FROM_ALL)
add_subdirectory("${VROOM_SOURCE_DIR}" source EXCLUDE_FROM_ALL)

add_executable(vroom-smoke main.cpp)
target_link_libraries(vroom-smoke PRIVATE vroom_source)
