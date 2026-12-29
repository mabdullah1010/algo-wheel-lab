cmake_minimum_required(VERSION 3.28)
project(algo_wheel_lab VERSION 0.1.0 LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)
set(CMAKE_EXPORT_COMPILE_COMMANDS ON)

option(AWL_WERROR "Treat warnings as errors" ON)
option(AWL_SANITIZE "Build with AddressSanitizer and UndefinedBehaviorSanitizer" OFF)
option(AWL_PLANT_BUG "Add tests with deliberate memory and UB bugs (CI uses this to prove the sanitizers fire)" OFF)

# Compile options shared by every target. This carries no library dependency,
# so cpp/stats may link it and stay dependency-free.
add_library(awl_options INTERFACE)
target_compile_options(awl_options INTERFACE
  -Wall -Wextra -Wpedantic -Wconversion -Wsign-conversion -Wshadow)
if(AWL_WERROR)
  target_compile_options(awl_options INTERFACE -Werror)
endif()
if(AWL_SANITIZE)
  target_compile_options(awl_options INTERFACE
    -fsanitize=address,undefined -fno-sanitize-recover=all -fno-omit-frame-pointer)
  target_link_options(awl_options INTERFACE -fsanitize=address,undefined)
endif()

add_subdirectory(cpp/core)
add_subdirectory(cpp/sim)
add_subdirectory(cpp/stats)

enable_testing()
add_subdirectory(tests)
