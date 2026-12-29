# Fails if cpp/stats gains I/O, threading, network or external dependencies.
# Usage: cmake -DSTATS_DIR=<path to cpp/stats> -P check_stats_purity.cmake
if(NOT STATS_DIR)
  message(FATAL_ERROR "STATS_DIR is not set")
endif()

set(forbidden_includes
  fstream iostream istream ostream cstdio filesystem thread mutex future
  condition_variable atomic semaphore latch barrier stop_token
  sys/socket.h netinet/in.h arpa/inet.h unistd.h pthread.h
  arrow parquet gtest librdkafka)

file(GLOB_RECURSE sources "${STATS_DIR}/*.hpp" "${STATS_DIR}/*.h" "${STATS_DIR}/*.cpp")
set(failed FALSE)
foreach(file IN LISTS sources)
  file(STRINGS "${file}" lines REGEX "^[ \t]*#[ \t]*include")
  foreach(line IN LISTS lines)
    foreach(name IN LISTS forbidden_includes)
      if(line MATCHES "[<\"/]${name}[>\"/.]")
        message(SEND_ERROR "${file}: forbidden include: ${line}")
        set(failed TRUE)
      endif()
    endforeach()
  endforeach()
endforeach()

file(READ "${STATS_DIR}/CMakeLists.txt" cmake_text)
foreach(word find_package FetchContent pkg_check_modules)
  if(cmake_text MATCHES "${word}")
    message(SEND_ERROR "${STATS_DIR}/CMakeLists.txt uses ${word}")
    set(failed TRUE)
  endif()
endforeach()

if(failed)
  message(FATAL_ERROR "cpp/stats must have no I/O, threads or dependencies")
endif()
message(STATUS "cpp/stats purity check passed")
