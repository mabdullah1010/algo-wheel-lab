# Integer price types, book state, event merge, clock. Filled in from milestone 1.
add_library(awl_core INTERFACE)
target_include_directories(awl_core INTERFACE include)
target_compile_features(awl_core INTERFACE cxx_std_20)
target_link_libraries(awl_core INTERFACE awl_options)
