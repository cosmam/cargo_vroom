#include "quote.h"

#include <fstream>
#include <gtest/gtest.h>

TEST(Quote, MatchesPublishedExamples) {
    std::ifstream examples(VROOM_TEST_DATA);
    ASSERT_TRUE(examples.is_open());
    int weight, expected;
    int count = 0;
    while (examples >> weight >> expected) {
        EXPECT_EQ(quote(weight), expected) << "weight=" << weight;
        ++count;
    }
    EXPECT_TRUE(examples.eof());
    EXPECT_EQ(count, 3);
}
