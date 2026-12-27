cmake_minimum_required(VERSION 3.16)
project(pes17_swiss C)

set(CMAKE_C_STANDARD 99)
set(CMAKE_C_STANDARD_REQUIRED ON)

add_library(swiss_core STATIC swiss_core.c)
target_include_directories(swiss_core PUBLIC ${CMAKE_CURRENT_SOURCE_DIR})

add_executable(test_swiss test_swiss.c)
target_link_libraries(test_swiss PRIVATE swiss_core)

if(WIN32)
    add_library(pes17_swiss SHARED pes17_swiss_dll.c pes17_swiss_overlay.c)
    target_link_libraries(pes17_swiss PRIVATE swiss_core d3d9 gdi32 user32)
    if(MINGW)
        target_link_options(pes17_swiss PRIVATE -static-libgcc -s)
    endif()
endif()
