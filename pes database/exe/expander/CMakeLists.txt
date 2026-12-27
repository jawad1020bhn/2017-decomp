cmake_minimum_required(VERSION 3.16)
project(pes17_expander C)

set(CMAKE_C_STANDARD 99)
set(CMAKE_C_STANDARD_REQUIRED ON)

add_library(expander_core STATIC expander_core.c expander_core.h)

add_executable(test_expander test_expander.c)
target_link_libraries(test_expander PRIVATE expander_core)

if(WIN32)
    add_library(pes17_expander SHARED
        expander_core.c
        pes17_expander_dll.c
    )
    target_link_libraries(pes17_expander PRIVATE user32 kernel32)
    set_target_properties(pes17_expander PROPERTIES PREFIX "" SUFFIX ".asi")
endif()
