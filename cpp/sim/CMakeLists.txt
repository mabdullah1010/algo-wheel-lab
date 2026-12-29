# Fill models, cost calculation, algorithms. Filled in from milestone 3.
add_library(awl_sim INTERFACE)
target_include_directories(awl_sim INTERFACE include)
target_link_libraries(awl_sim INTERFACE awl_core)
