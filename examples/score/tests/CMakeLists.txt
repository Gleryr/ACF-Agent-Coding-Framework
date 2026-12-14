cmake_minimum_required(VERSION 3.21)
project(ScoreExample LANGUAGES CXX)

set(SOURCE_ROOT "" CACHE PATH "Directory containing the candidate Score.cpp")
if(NOT EXISTS "${SOURCE_ROOT}/Score.cpp")
    message(FATAL_ERROR "Set SOURCE_ROOT to the directory containing Score.cpp")
endif()

enable_testing()
add_executable(score_test ScoreTest.cpp "${SOURCE_ROOT}/Score.cpp")
set_target_properties(score_test PROPERTIES
    CXX_STANDARD 11
    CXX_STANDARD_REQUIRED ON
    CXX_EXTENSIONS OFF
)

add_test(NAME score_minimum COMMAND score_test 0 0)
add_test(NAME score_in_range COMMAND score_test 42 42)
add_test(NAME score_maximum COMMAND score_test 100 100)
add_test(NAME score_below_range COMMAND score_test -5 0)
add_test(NAME score_above_range COMMAND score_test 123 100)
