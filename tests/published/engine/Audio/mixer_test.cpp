#include <gtest/gtest.h>

#include "audio/mixer.h"

TEST(Mixer, NamesTheFormat) { EXPECT_EQ(describe(Audio::Flac).substr(0, 7), "Flac on"); }
