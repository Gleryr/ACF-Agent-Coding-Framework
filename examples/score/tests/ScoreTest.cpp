#include <cstdlib>
#include <iostream>

int Score(int points);

int main(int argc, char* argv[])
{
    if (argc != 3) {
        std::cerr << "Expected an input value and an expected score.\n";
        return EXIT_FAILURE;
    }

    const int points = std::atoi(argv[1]);
    const int expected = std::atoi(argv[2]);
    const int actual = Score(points);
    if (actual != expected) {
        std::cerr << "Score(" << points << ") returned " << actual << ", expected " << expected << '\n';
        return EXIT_FAILURE;
    }
    return EXIT_SUCCESS;
}
