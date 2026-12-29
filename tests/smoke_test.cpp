#include <gtest/gtest.h>

#include "awl/core/spec_version.hpp"
#include "awl/stats/api_version.hpp"

TEST(Smoke, SpecVersionMatchesSpecFile) { EXPECT_EQ(awl::core::kSpecVersion, 1); }

TEST(Smoke, StatsLibraryLinks) { EXPECT_EQ(awl::stats::kApiVersion, 0); }
