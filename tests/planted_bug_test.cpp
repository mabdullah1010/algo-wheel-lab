// Compiled only with -DAWL_PLANT_BUG=ON. CI builds this with the sanitizers and
// expects the run to FAIL. If it ever passes, the sanitizer setup is broken.
#include <gtest/gtest.h>

#include <climits>

TEST(PlantedBug, HeapBufferOverflow) {
  int* data = new int[4]{1, 2, 3, 4};
  volatile int index = 4;  // one past the end
  volatile int value = data[index];
  (void)value;
  delete[] data;
}

TEST(PlantedBug, SignedOverflow) {
  volatile int big = INT_MAX;
  volatile int result = big + 1;
  (void)result;
}
