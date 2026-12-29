# Experiment designs and tests. No file, network or thread dependencies: this
# library has to compile to WebAssembly unchanged. tests/check_stats_purity.cmake
# enforces that. Only awl_options (compile flags, no code) may be linked.
add_library(awl_stats INTERFACE)
target_include_directories(awl_stats INTERFACE include)
target_compile_features(awl_stats INTERFACE cxx_std_20)
target_link_libraries(awl_stats INTERFACE awl_options)
