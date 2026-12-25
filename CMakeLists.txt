cmake_minimum_required(VERSION 3.16)
project(ncaa2k2 C)

set(CMAKE_C_STANDARD 11)
set(CMAKE_C_STANDARD_REQUIRED ON)

# First-link build is Debug (-O0): the generated C for an 8 MB image is big.
if(NOT CMAKE_BUILD_TYPE)
    set(CMAKE_BUILD_TYPE Debug)
endif()

# dcrecomp is a sibling top-level project; works as a subdirectory.
add_subdirectory(${CMAKE_CURRENT_SOURCE_DIR}/dcrecomp dcrecomp_build EXCLUDE_FROM_ALL)

file(GLOB GAME_SOURCES CONFIGURE_DEPENDS ${CMAKE_CURRENT_SOURCE_DIR}/src/game/*.c)
file(GLOB LOADER_SOURCES CONFIGURE_DEPENDS ${CMAKE_CURRENT_SOURCE_DIR}/src/loader/*.c)

add_executable(ncaa2k2
    main.c
    stubs.c
    ${GAME_SOURCES}
    ${LOADER_SOURCES}
)

target_include_directories(ncaa2k2 PRIVATE
    ${CMAKE_CURRENT_SOURCE_DIR}/include
)

# Declare call targets that the generated tree uses without a prototype
# (BIOS/loader-region addresses below the load base) without editing the
# generated code and without demoting implicit-declaration globally.
target_compile_options(ncaa2k2 PRIVATE
    -include ${CMAKE_CURRENT_SOURCE_DIR}/include/stubs.h
)

target_link_libraries(ncaa2k2 PRIVATE dcrecomp_core m)

# Resolve the sampler's native backtrace() frames with addr2line.
target_link_options(ncaa2k2 PRIVATE
    $<$<CONFIG:Debug>:-rdynamic>
)
