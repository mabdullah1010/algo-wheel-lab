find_package(GTest CONFIG REQUIRED)
include(GoogleTest)

add_executable(awl_tests smoke_test.cpp)
if(AWL_PLANT_BUG)
  target_sources(awl_tests PRIVATE planted_bug_test.cpp)
endif()
target_link_libraries(awl_tests PRIVATE awl_core awl_sim awl_stats awl_options GTest::gtest_main)
gtest_discover_tests(awl_tests)

add_test(NAME stats_purity
  COMMAND ${CMAKE_COMMAND} -DSTATS_DIR=${PROJECT_SOURCE_DIR}/cpp/stats
          -P ${CMAKE_CURRENT_SOURCE_DIR}/check_stats_purity.cmake)
